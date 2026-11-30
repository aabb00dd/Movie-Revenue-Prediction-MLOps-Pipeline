"""Paths shared by the training and inference entry points."""

from os import environ
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
DATA_PATH = Path(
    environ.get("MOVIE_DATA_PATH", ROOT_DIR / "data/raw/TMDB_movie_dataset_v11.csv")
)
MODELS_DIR = Path(environ.get("MOVIE_MODELS_DIR", ROOT_DIR / "models"))
MODEL_PATH = MODELS_DIR / "revenue_model.joblib"
PREPROCESSING_PATH = MODELS_DIR / "preprocessing.joblib"
FEATURE_COLUMNS_PATH = MODELS_DIR / "feature_columns.json"
TOP_COMPANIES_PATH = MODELS_DIR / "top_100_companies.json"
TOP_KEYWORDS_PATH = MODELS_DIR / "top_100_keywords.json"
METADATA_PATH = MODELS_DIR / "model_metadata.json"
MLFLOW_TRACKING_URI = environ.get(
    "MLFLOW_TRACKING_URI", f"sqlite:///{ROOT_DIR / 'mlflow.db'}"
)
TARGET_DEFINITION = (
    "Revenue strictly above the median revenue of the cleaned training split"
)
