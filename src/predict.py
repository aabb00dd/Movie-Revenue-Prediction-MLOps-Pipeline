"""Load a trusted release once and use its matched preprocessing and classifier."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from os import environ
from pathlib import Path
from typing import Any, TypedDict

import joblib
import pandas as pd
from xgboost import XGBClassifier

from src.config import MODELS_DIR, TARGET_DEFINITION
from src.features import load_feature_artifacts, transform_features

BUNDLE_FILES = frozenset(
    {
        "revenue_model.joblib",
        "preprocessing.joblib",
        "feature_columns.json",
        "model_metadata.json",
    }
)


class Prediction(TypedDict):
    prediction: str
    prediction_class: int
    high_revenue_probability: float
    target_definition: str
    model: str
    feature_count: int
    model_version: str


@dataclass(frozen=True)
class Runtime:
    model: XGBClassifier
    preprocessing: dict[str, Any]
    version: str
    target: str


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_manifest(
    directory: Path, expected_version: str, expected_hash: str
) -> None:
    manifest_path = directory / "release_manifest.json"
    if not manifest_path.exists() and not (expected_version or expected_hash):
        return
    if expected_hash and digest(manifest_path) != expected_hash:
        raise ValueError("Release manifest checksum mismatch")
    manifest = json.loads(manifest_path.read_text())
    hashes = manifest["files"]
    if set(hashes) != BUNDLE_FILES or any(
        digest(directory / file) != checksum for file, checksum in hashes.items()
    ):
        raise ValueError("Release file checksum mismatch")


@lru_cache(maxsize=1)
def load_runtime() -> Runtime:
    return load_release(
        MODELS_DIR,
        environ.get("MOVIE_MODEL_VERSION", ""),
        environ.get("MOVIE_MANIFEST_SHA256", ""),
    )


def load_release(directory: Path, expected_version: str, expected_hash: str) -> Runtime:
    validate_manifest(directory, expected_version, expected_hash)
    metadata_path = directory / "model_metadata.json"
    metadata = json.loads(metadata_path.read_text()) if metadata_path.is_file() else {}
    model_path = directory / "revenue_model.joblib"
    if not model_path.is_file():
        raise FileNotFoundError(model_path)
    release = str(metadata.get("model_version") or "local-unregistered")
    if expected_version and release != expected_version:
        raise ValueError("Loaded model version differs from the configured release")
    model = joblib.load(model_path)
    preprocessing = load_feature_artifacts(directory)
    if not isinstance(model, XGBClassifier):
        raise ValueError("Unexpected classifier type")
    if model.feature_names_in_.tolist() != preprocessing["feature_columns"]:
        raise ValueError("The model and preprocessing feature schemas differ")
    target = metadata.get("target_definition", TARGET_DEFINITION)
    return Runtime(model, preprocessing, release, target)


def predict_movies(movies: list[dict[str, object]]) -> list[Prediction]:
    runtime = load_runtime()
    features = transform_features(pd.DataFrame(movies), artifacts=runtime.preprocessing)
    probabilities = runtime.model.predict_proba(features)[:, 1]
    return [
        {
            "prediction": "high_revenue" if probability >= 0.5 else "low_revenue",
            "prediction_class": int(probability >= 0.5),
            "high_revenue_probability": float(probability),
            "target_definition": runtime.target,
            "model": "XGBoost",
            "model_version": runtime.version,
            "feature_count": int(features.shape[1]),
        }
        for probability in probabilities
    ]


def predict_movie_revenue(movie_data: dict[str, object]) -> Prediction:
    return predict_movies([movie_data])[0]
