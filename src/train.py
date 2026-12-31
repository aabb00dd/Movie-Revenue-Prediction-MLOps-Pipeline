"""Evaluate an XGBoost candidate using chronological, label-mature release cohorts."""

import argparse
import hashlib
import json
from datetime import UTC, date, datetime
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import mlflow
import mlflow.xgboost
import pandas as pd
from pydantic import BaseModel, Field
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from xgboost import XGBClassifier

from src.config import DATA_PATH, MLFLOW_TRACKING_URI, MODELS_DIR, TARGET_DEFINITION
from src.data import PRE_RELEASE_COLUMNS, clean_tmdb_data, label_revenue, load_raw_data
from src.features import fit_transform_features, transform_features
from src.predict import load_release
from src.registry import current_version, export

RANDOM_SEED = 42
EXPERIMENT_NAME = "movie-revenue-prediction"
MODEL_NAME = "movie-revenue"
OBSERVATION_FIELDS = ["budget", "runtime", "release_date"]


class Protocol(BaseModel):
    observed_through: date | None = None
    label_lag_days: int = Field(default=365, ge=0)
    min_test_rows: int = Field(default=100, ge=2)
    min_test_auc: float = Field(default=0.7, gt=0.5, le=1)
    min_test_f1: float = Field(default=0.55, gt=0, le=1)
    min_auc_gain_over_dummy: float = Field(default=0.05, gt=0, le=0.5)
    max_incumbent_auc_loss: float = Field(default=0.02, ge=0, le=1)
    max_incumbent_f1_loss: float = Field(default=0.03, ge=0, le=1)


class Incumbent(BaseModel):
    version: str
    holdout_after: date
    source_sha256: str
    threshold: float = Field(gt=0, allow_inf_nan=False)
    target_definition: str


def split_movies(
    movies: pd.DataFrame, incumbent: Incumbent | None = None
) -> tuple[dict[str, pd.DataFrame], float]:
    """Keep release days intact and reuse the original target for comparisons."""
    movies = movies.sort_values("release_date", kind="stable")
    dates = movies["release_date"]
    if incumbent is None:
        validation_start, test_start = dates.iloc[
            [len(movies) * 3 // 5, len(movies) * 4 // 5]
        ]
    else:
        test_start = pd.Timestamp(incumbent.holdout_after) + pd.Timedelta(days=1)
        earlier = dates.loc[dates.lt(test_start)]
        if earlier.empty:
            raise ValueError(
                "The refreshed snapshot needs releases before the new holdout."
            )
        validation_start = earlier.iloc[len(earlier) * 4 // 5]
    splits = {
        "train": movies.loc[dates.lt(validation_start)],
        "validation": movies.loc[dates.ge(validation_start) & dates.lt(test_start)],
        "test": movies.loc[dates.ge(test_start)],
    }
    threshold = (
        incumbent.threshold if incumbent else float(splits["train"]["revenue"].median())
    )
    for key, rows in splits.items():
        labels = label_revenue(rows, threshold)
        if labels.nunique() != 2:
            raise ValueError(
                f"The chronological {key} split must contain both classes."
            )
        splits[key] = rows.assign(high_revenue=labels)
    return splits, threshold


def build_model(max_depth: int, n_estimators: int) -> XGBClassifier:
    return XGBClassifier(
        n_estimators=n_estimators,
        max_depth=max_depth,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        objective="binary:logistic",
        eval_metric="logloss",
        random_state=RANDOM_SEED,
        n_jobs=2,
    )


def evaluate_model(
    model, features: pd.DataFrame, labels: pd.Series
) -> dict[str, float]:
    probabilities = model.predict_proba(features)[:, 1]
    predicted = probabilities >= 0.5
    return {
        "accuracy": float(accuracy_score(labels, predicted)),
        "precision": float(precision_score(labels, predicted, zero_division=0)),
        "recall": float(recall_score(labels, predicted, zero_division=0)),
        "f1": float(f1_score(labels, predicted, zero_division=0)),
        "roc_auc": float(roc_auc_score(labels, probabilities)),
    }


def quality_gate(
    protocol: Protocol,
    test_rows: int,
    candidate: dict[str, float],
    dummy: dict[str, float],
    incumbent: dict[str, float] | None = None,
) -> dict[str, bool]:
    checks = {
        "minimum_test_rows": test_rows >= protocol.min_test_rows,
        "minimum_test_auc": candidate["roc_auc"] >= protocol.min_test_auc,
        "minimum_test_f1": candidate["f1"] >= protocol.min_test_f1,
        "outperforms_dummy_auc": (
            candidate["roc_auc"] - dummy["roc_auc"] >= protocol.min_auc_gain_over_dummy
        ),
    }
    if incumbent is not None:
        checks["incumbent_auc_tolerance"] = (
            candidate["roc_auc"]
            >= incumbent["roc_auc"] - protocol.max_incumbent_auc_loss
        )
        checks["incumbent_f1_tolerance"] = (
            candidate["f1"] >= incumbent["f1"] - protocol.max_incumbent_f1_loss
        )
    return checks


def prepare_splits(
    data_path: Path, protocol: Protocol, incumbent: Incumbent | None = None
):
    if (
        protocol.observed_through is not None
        and protocol.observed_through > date.today()
    ):
        raise ValueError("The observation date cannot be in the future.")
    with data_path.open("rb") as stream:
        sha256 = hashlib.file_digest(stream, "sha256").hexdigest()
    if incumbent is not None:
        if sha256 == incumbent.source_sha256:
            raise ValueError("Retraining requires a refreshed publisher snapshot.")
        if protocol.observed_through is None:
            raise ValueError("Set the refreshed snapshot date with --observed-through.")
    raw = load_raw_data(data_path, pre_release=True)
    clean = clean_tmdb_data(raw)
    if len(clean) < 10:
        raise ValueError("Training requires at least ten qualifying releases.")
    observed = (
        pd.Timestamp(protocol.observed_through)
        if protocol.observed_through
        else clean["release_date"].max()
    )
    mature_through = observed - pd.Timedelta(days=protocol.label_lag_days)
    mature = clean.loc[clean["release_date"].le(mature_through)]
    if len(mature) < 10:
        raise ValueError("Fewer than ten releases have sufficient label follow-up.")
    return split_movies(mature, incumbent), {
        "filename": data_path.name,
        "sha256": sha256,
        "source_rows": len(raw),
        "eligible_before_label_lag": len(clean),
        "excluded_by_label_lag": len(clean) - len(mature),
        "observed_through": str(observed.date()),
        "observed_through_inferred": protocol.observed_through is None,
        "mature_through": str(mature_through.date()),
    }


def train(
    data_path: Path = DATA_PATH,
    models_dir: Path = MODELS_DIR,
    *,
    protocol: Protocol | None = None,
    model_name: str = MODEL_NAME,
    compare_champion: bool = False,
) -> dict:
    protocol = protocol or Protocol()
    models_dir = models_dir.resolve()
    models_dir.parent.mkdir(parents=True, exist_ok=True)
    if models_dir.exists() and any(models_dir.iterdir()):
        raise FileExistsError(
            "Choose a new, empty release directory for training output."
        )

    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    with TemporaryDirectory(dir=models_dir.parent) as temp_dir:
        incumbent = None
        incumbent_runtime = None
        if compare_champion:
            client = mlflow.tracking.MlflowClient()
            champion = current_version(client, model_name)
            if champion is None:
                raise ValueError(
                    "Promote an initial model before comparing a retrained candidate."
                )
            directory = Path(temp_dir) / "incumbent"
            release = export(client, model_name, champion, directory)
            prior = json.loads((directory / "model_metadata.json").read_text())
            incumbent = Incumbent(
                version=champion,
                holdout_after=date.fromisoformat(prior["source"]["mature_through"]),
                source_sha256=prior["source"]["sha256"],
                threshold=prior["revenue_median_threshold"],
                target_definition=prior["target_definition"],
            )
            incumbent_runtime = load_release(
                directory, champion, release["manifest_sha256"]
            )

        (splits, threshold), source = prepare_splits(data_path, protocol, incumbent)
        selected_columns = [
            col for col in PRE_RELEASE_COLUMNS if col in splits["train"]
        ]
        raw = {name: rows[selected_columns] for name, rows in splits.items()}
        outcome = {name: rows["high_revenue"] for name, rows in splits.items()}
        mlflow.set_experiment(EXPERIMENT_NAME)
        artifacts = Path(temp_dir) / "bundle"
        features = {
            "train": fit_transform_features(raw["train"], artifacts_dir=artifacts)
        }
        for name in ("validation", "test"):
            features[name] = transform_features(raw[name], artifacts_dir=artifacts)
        estimators = {
            "dummy_prior": DummyClassifier(strategy="prior"),
            "logistic": LogisticRegression(max_iter=1000, random_state=RANDOM_SEED),
            "xgb_depth3": build_model(max_depth=3, n_estimators=180),
            "xgb_depth6": build_model(max_depth=6, n_estimators=300),
        }
        validation = {}
        for name, estimator in estimators.items():
            estimator.fit(features["train"], outcome["train"])
            validation[name] = evaluate_model(
                estimator, features["validation"], outcome["validation"]
            )
        selected = max(
            ("xgb_depth3", "xgb_depth6"), key=lambda name: validation[name]["roc_auc"]
        )
        model = estimators[selected]
        final = {
            name: evaluate_model(estimators[name], features["test"], outcome["test"])
            for name in ("dummy_prior", "logistic", selected)
        }
        if incumbent_runtime is not None:
            incumbent_features = transform_features(
                raw["test"], artifacts=incumbent_runtime.preprocessing
            )
            final["incumbent"] = evaluate_model(
                incumbent_runtime.model, incumbent_features, outcome["test"]
            )
        checks = quality_gate(
            protocol,
            len(splits["test"]),
            final[selected],
            final["dummy_prior"],
            final.get("incumbent"),
        )
        metadata = {
            "model_type": "XGBClassifier",
            "target_definition": incumbent.target_definition
            if incumbent
            else TARGET_DEFINITION,
            "target_threshold_source": "incumbent" if incumbent else "training_median",
            "decision_probability": 0.5,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "source": source,
            "protocol": protocol.model_dump(mode="json"),
            "random_seed": RANDOM_SEED,
            "candidate": selected,
            "feature_count": features["train"].shape[1],
            "feature_inputs": selected_columns,
            "revenue_median_threshold": threshold,
            "splits": {
                name: {
                    "rows": len(rows),
                    "high_revenue_rows": int(outcome[name].sum()),
                    "first_release": str(rows["release_date"].min().date()),
                    "last_release": str(rows["release_date"].max().date()),
                }
                for name, rows in splits.items()
            },
            "validation": validation,
            "test": final,
            "quality_checks": checks,
            "quality_gate_passed": all(checks.values()),
            "model_parameters": {
                name: value
                for name, value in model.get_params().items()
                if name != "missing"
            },
        }
        if incumbent is not None:
            metadata["incumbent"] = incumbent.model_dump(mode="json")
        joblib.dump(model, artifacts / "revenue_model.joblib")
        with mlflow.start_run(run_name="chronological_release_evaluation") as run:
            metadata["run_id"] = run.info.run_id
            (artifacts / "model_metadata.json").write_text(
                json.dumps(metadata, indent=2, allow_nan=False) + "\n"
            )
            mlflow.log_params(
                {
                    "data_sha256": source["sha256"],
                    "candidate": selected,
                    "revenue_median_threshold": threshold,
                    "random_seed": RANDOM_SEED,
                    "quality_gate_passed": all(checks.values()),
                    "label_lag_days": protocol.label_lag_days,
                    **({"incumbent_version": incumbent.version} if incumbent else {}),
                }
            )
            mlflow.log_metrics(
                {
                    f"{split}_{name}_{metric}": value
                    for split, results in (("validation", validation), ("test", final))
                    for name, metrics in results.items()
                    for metric, value in metrics.items()
                }
            )
            for split, filename in (
                ("train", "reference.csv"),
                ("test", "label_replay.csv"),
            ):
                sample = raw[split][OBSERVATION_FIELDS].sample(
                    n=min(1500, len(raw[split])), random_state=RANDOM_SEED
                )
                if split == "test":
                    sample = sample.assign(
                        high_revenue=outcome[split].loc[sample.index]
                    )
                sample.to_csv(Path(temp_dir) / filename, index=False)
                mlflow.log_artifact(
                    str(Path(temp_dir) / filename), artifact_path="monitoring"
                )
            xgb_package = (
                "xgboost-cpu" if version_installed("xgboost-cpu") else "xgboost"
            )
            logged = mlflow.xgboost.log_model(
                model,
                name="candidate",
                signature=mlflow.models.infer_signature(
                    features["train"].head(5), model.predict(features["train"].head(5))
                ),
                pip_requirements=[
                    f"{name}=={version(name)}"
                    for name in (xgb_package, "pandas", "scikit-learn", "joblib")
                ],
                extra_files=[str(item) for item in sorted(artifacts.iterdir())],
                registered_model_name=model_name,
                tags={"quality_gate_passed": str(all(checks.values())).lower()},
            )
            metadata["registered_model"] = model_name
            metadata["model_version"] = str(logged.registered_model_version)
            mlflow.tracking.MlflowClient().set_model_version_tag(
                model_name,
                metadata["model_version"],
                "quality_gate_passed",
                str(all(checks.values())).lower(),
            )
            (artifacts / "model_metadata.json").write_text(
                json.dumps(metadata, indent=2, allow_nan=False) + "\n"
            )
            mlflow.log_artifact(
                str(artifacts / "model_metadata.json"), artifact_path="evaluation"
            )
        artifacts.rename(models_dir)
    print(json.dumps(metadata, indent=2))
    return metadata


def version_installed(name: str) -> bool:
    from importlib.metadata import PackageNotFoundError

    try:
        version(name)
    except PackageNotFoundError:
        return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DATA_PATH)
    parser.add_argument("--models", type=Path, default=MODELS_DIR)
    parser.add_argument("--observed-through", type=date.fromisoformat)
    parser.add_argument("--label-lag-days", type=int, default=365)
    parser.add_argument("--model-name", default=MODEL_NAME)
    parser.add_argument(
        "--compare-champion",
        action="store_true",
        help="compare on a new labelled cohort after the champion's holdout",
    )
    args = parser.parse_args()
    train(
        args.data,
        args.models,
        protocol=Protocol(
            observed_through=args.observed_through, label_lag_days=args.label_lag_days
        ),
        model_name=args.model_name,
        compare_champion=args.compare_champion,
    )


if __name__ == "__main__":
    main()
