"""Score labelled historical rows from the pinned evaluation split."""

import argparse
import json
from pathlib import Path

import pandas as pd

from src.data import PRE_RELEASE_COLUMNS
from src.features import transform_features
from src.predict import load_runtime
from src.train import Incumbent, Protocol, prepare_splits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--evaluation", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    metadata = json.loads(args.evaluation.read_text())
    protocol = Protocol.model_validate(metadata["protocol"])
    incumbent = (
        Incumbent.model_validate(metadata["incumbent"])
        if "incumbent" in metadata
        else None
    )
    (splits, threshold), source = prepare_splits(args.data, protocol, incumbent)
    if (
        source["sha256"] != metadata["source"]["sha256"]
        or threshold != metadata["revenue_median_threshold"]
    ):
        raise ValueError("Replay must use the exact audited data and target threshold")
    runtime = load_runtime()
    args.out.mkdir(parents=True, exist_ok=True)
    columns = [field for field in PRE_RELEASE_COLUMNS if field in splits["test"]]
    for split, filename in (("train", "reference.csv"), ("test", "current.csv")):
        sample = splits[split].sample(n=min(1500, len(splits[split])), random_state=42)
        sample[["budget", "runtime", "release_date"]].to_csv(
            args.out / filename, index=False
        )
        if split == "test":
            features = transform_features(
                sample[columns], artifacts=runtime.preprocessing
            )
            result = pd.DataFrame(
                {
                    "high_revenue": sample["high_revenue"],
                    "probability": runtime.model.predict_proba(features)[:, 1],
                }
            )
            result.to_csv(args.out / "labelled-predictions.csv", index=False)


if __name__ == "__main__":
    main()
