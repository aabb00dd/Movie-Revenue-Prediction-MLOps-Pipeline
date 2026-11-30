"""Train and evaluate the XGBoost baseline with a held-out test split."""

import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import mlflow
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import train_test_split
from xgboost import XGBClassifier

from src.config import DATA_PATH, MLFLOW_TRACKING_URI, MODELS_DIR, TARGET_DEFINITION
from src.data import label_revenue, load_and_clean_data
from src.features import fit_transform_features, transform_features

RANDOM_SEED = 42
TEST_SIZE = 0.2
EXPERIMENT_NAME = "movie-revenue-prediction"


def build_model() -> XGBClassifier:
    return XGBClassifier(
        n_estimators=300,
        max_depth=6,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        objective="binary:logistic",
        eval_metric="logloss",
        random_state=RANDOM_SEED,
        n_jobs=-1,
    )


def split_movies(movies: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Split raw rows before deriving labels or fitting preprocessing."""
    train_rows, test_rows = train_test_split(
        movies, test_size=TEST_SIZE, random_state=RANDOM_SEED
    )
    threshold = float(train_rows["revenue"].median())
    return (
        train_rows.assign(high_revenue=label_revenue(train_rows, threshold)),
        test_rows.assign(high_revenue=label_revenue(test_rows, threshold)),
        threshold,
    )


def evaluate_model(
    model: XGBClassifier, features: pd.DataFrame, labels: pd.Series
) -> dict[str, float]:
    predictions = model.predict(features)
    probabilities = model.predict_proba(features)[:, 1]
    return {
        "accuracy": float(accuracy_score(labels, predictions)),
        "f1_score": float(f1_score(labels, predictions, zero_division=0)),
        "roc_auc": float(roc_auc_score(labels, probabilities)),
    }


def train(data_path: Path = DATA_PATH, models_dir: Path = MODELS_DIR) -> None:
    movies = load_and_clean_data(data_path)
    if len(movies) < 10:
        raise ValueError(
            "Training requires at least ten usable rows and both classes in each split."
        )
    train_rows, test_rows, threshold = split_movies(movies)
    y_train = train_rows["high_revenue"]
    y_test = test_rows["high_revenue"]
    if y_train.nunique() != 2 or y_test.nunique() != 2:
        raise ValueError(
            "The training split and holdout must each contain both revenue classes."
        )

    models_dir.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT_NAME)

    with TemporaryDirectory(dir=models_dir.parent) as temp_dir:
        artifacts = Path(temp_dir)
        x_train = fit_transform_features(train_rows, artifacts_dir=artifacts)
        x_test = transform_features(test_rows, artifacts_dir=artifacts)
        model = build_model()
        model.fit(x_train, y_train)
        metrics = evaluate_model(model, x_test, y_test)
        majority = int(y_train.mode().iloc[0])
        metrics["majority_baseline_accuracy"] = float(y_test.eq(majority).mean())
        metadata = {
            "model_type": "XGBClassifier",
            "target_definition": TARGET_DEFINITION,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "train_rows": len(train_rows),
            "test_rows": len(test_rows),
            "feature_count": x_train.shape[1],
            "revenue_median_threshold": threshold,
            "model_params": {
                name: value
                for name, value in model.get_params().items()
                if name != "missing"
            },
            "metrics": metrics,
        }
        joblib.dump(model, artifacts / "revenue_model.joblib")
        (artifacts / "model_metadata.json").write_text(
            json.dumps(metadata, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        with mlflow.start_run(run_name="xgboost_high_revenue_baseline"):
            mlflow.log_params(
                {
                    "target_definition": TARGET_DEFINITION,
                    "revenue_median_threshold": threshold,
                    "train_rows": len(train_rows),
                    "test_rows": len(test_rows),
                    "feature_count": x_train.shape[1],
                    "random_state": RANDOM_SEED,
                    "test_size": TEST_SIZE,
                    "n_estimators": model.n_estimators,
                    "max_depth": model.max_depth,
                    "learning_rate": model.learning_rate,
                }
            )
            mlflow.log_metrics(metrics)
            mlflow.log_artifacts(str(artifacts))

        # Build every artifact before replacing files. Stop inference before training
        # into its artifact directory, or use a separate directory for each run.
        for artifact in artifacts.iterdir():
            artifact.replace(models_dir / artifact.name)

    print(json.dumps(metadata["metrics"], indent=2))


if __name__ == "__main__":
    train()
