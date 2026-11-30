"""Generate a small, deterministic artifact set for integration checks."""

import json
import sys
from pathlib import Path

import joblib
import pandas as pd
from xgboost import XGBClassifier

from src.features import fit_transform_features

PAYLOAD = {
    "budget": 50_000_000,
    "runtime": 120,
    "release_date": "2026-07-10",
    "genres": ["action"],
}


def create_artifacts(artifact_path: Path) -> tuple[Path, pd.DataFrame, pd.DataFrame]:
    movies = pd.DataFrame(
        [
            {
                **PAYLOAD,
                "budget": 100_000 * (index + 1),
                "genres": ["comedy" if index < 8 else "action"],
            }
            for index in range(16)
        ]
    )
    features = fit_transform_features(movies, artifacts_dir=artifact_path)
    model = XGBClassifier(n_estimators=5, max_depth=2, random_state=42, n_jobs=1)
    model.fit(features, [int(index >= 8) for index in range(16)])
    joblib.dump(model, artifact_path / "revenue_model.joblib")
    (artifact_path / "model_metadata.json").write_text(
        json.dumps({"target_definition": "test fixture"}), encoding="utf-8"
    )
    return artifact_path, movies, features


if __name__ == "__main__":
    create_artifacts(Path(sys.argv[1]))
