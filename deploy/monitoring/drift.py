"""Compare a current input window with a historical reference using Evidently."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from evidently import DataDefinition, Dataset, Report
from evidently.metrics import ValueDrift
from prometheus_client import CollectorRegistry, Gauge, push_to_gateway
from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score

FEATURES = ["budget", "runtime", "release_year"]


def load_window(path: Path) -> pd.DataFrame:
    rows = pd.read_csv(path, usecols=["budget", "runtime", "release_date"])
    rows["release_year"] = pd.to_datetime(
        rows.pop("release_date"), errors="coerce"
    ).dt.year
    return rows.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)


def calculate(reference, current, alpha: float, drift_share: float):
    if not 0 < alpha < 1 or not 0 < drift_share <= 1:
        raise ValueError(
            "Significance and drift-share thresholds must be probabilities"
        )
    if min(reference.count().min(), current.count().min()) < 50:
        raise ValueError(
            "At least 50 complete observations per feature and window are required"
        )
    definition = DataDefinition(numerical_columns=FEATURES)
    report = Report(
        [ValueDrift(column=field, method="ks", threshold=alpha) for field in FEATURES]
    ).run(
        current_data=Dataset.from_pandas(current, data_definition=definition),
        reference_data=Dataset.from_pandas(reference, data_definition=definition),
    )
    details = {
        item["config"]["column"]: {
            "p_value": float(item["value"]),
            "detected": bool(item["value"] < alpha),
        }
        for item in report.dict()["metrics"]
    }
    fraction = sum(field["detected"] for field in details.values()) / len(FEATURES)
    return report, {
        "method": "Evidently two-sample Kolmogorov-Smirnov",
        "significance": alpha,
        "drift_share_threshold": drift_share,
        "baseline_rows": len(reference),
        "current_rows": len(current),
        "feature_results": details,
        "reference_missing": {
            name: int(reference[name].isna().sum()) for name in FEATURES
        },
        "current_missing": {name: int(current[name].isna().sum()) for name in FEATURES},
        "drift_share": fraction,
        "drift_detected": fraction >= drift_share,
    }


def labelled_results(file: Path):
    predictions = pd.read_csv(file, usecols=["high_revenue", "probability"])
    actual = predictions["high_revenue"]
    probabilities = predictions["probability"]
    if set(actual.unique()) != {0, 1} or not probabilities.between(0, 1).all():
        raise ValueError(
            "Labelled replay needs both binary classes and valid predicted probabilities"
        )
    chosen = probabilities >= 0.5
    return len(actual), {
        "roc_auc": roc_auc_score(actual, probabilities),
        "f1": f1_score(actual, chosen, zero_division=0),
        "precision": precision_score(actual, chosen, zero_division=0),
        "recall": recall_score(actual, chosen, zero_division=0),
    }


def emit_quality(gateway: str, values: list[tuple]):
    registry = CollectorRegistry()
    scores = Gauge(
        "movie_model_quality_score",
        "Performance against labels",
        ["model", "scope", "metric"],
        registry=registry,
    )
    sizes = Gauge(
        "movie_model_quality_labelled_rows",
        "Number of evaluated ground-truth labels",
        ["model", "scope"],
        registry=registry,
    )
    for name, scope, rows, results in values:
        sizes.labels(name, scope).set(rows)
        for metric, score in results.items():
            scores.labels(name, scope, metric).set(score)
    push_to_gateway(gateway, job="movie-model-quality", registry=registry)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--simulate-shift", action="store_true", help="multiply current budgets by 30"
    )
    parser.add_argument("--alpha", type=float, default=0.01)
    parser.add_argument("--drift-share", type=float, default=1 / 3)
    parser.add_argument("--pushgateway")
    parser.add_argument(
        "--evaluation", type=Path, help="original labelled evaluation receipt"
    )
    parser.add_argument("--labelled-predictions", type=Path)
    parser.add_argument("--model-version", default="local")
    args = parser.parse_args()
    reference, current = load_window(args.reference), load_window(args.current)
    if args.simulate_shift:
        current["budget"] *= 30
    report, metrics = calculate(reference, current, args.alpha, args.drift_share)
    metrics["input_scope"] = (
        "simulated budget shift x30" if args.simulate_shift else "unmodified replay"
    )
    metrics["observed_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    quality = []
    if args.evaluation:
        evaluation = json.loads(args.evaluation.read_text())
        for model, result in evaluation["test"].items():
            model_version = (
                evaluation["incumbent"]["version"]
                if model == "incumbent"
                else evaluation["model_version"]
            )
            quality.append(
                (
                    f"{model}-v{model_version}",
                    "later_labelled_holdout"
                    if "incumbent" in evaluation
                    else "chronological_holdout",
                    evaluation["splits"]["test"]["rows"],
                    result,
                )
            )
    if args.labelled_predictions:
        size, scores = labelled_results(args.labelled_predictions)
        quality.append((args.model_version, "historical_label_replay", size, scores))
        metrics["labelled_replay"] = {
            "rows": size,
            "metrics": scores,
            "model_version": args.model_version,
        }
    if args.pushgateway:
        registry = CollectorRegistry()
        Gauge(
            "movie_drift_detected",
            "Whether the feature drift threshold was exceeded",
            registry=registry,
        ).set(metrics["drift_detected"])
        flag = Gauge(
            "movie_feature_drift_detected",
            "Feature drift flags",
            ["feature"],
            registry=registry,
        )
        for name, result in metrics["feature_results"].items():
            flag.labels(name).set(result["detected"])
        push_to_gateway(args.pushgateway, job="movie-drift", registry=registry)
        if quality:
            emit_quality(args.pushgateway, quality)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "drift.json").write_text(
        json.dumps(metrics, indent=2, allow_nan=False) + "\n"
    )
    report.save_html(str(args.out / "drift.html"))
    print(json.dumps(metrics, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
