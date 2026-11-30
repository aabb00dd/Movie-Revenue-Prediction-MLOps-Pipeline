"""Clean TMDB data and define labels from the training split."""

from pathlib import Path

import numpy as np
import pandas as pd

from src.config import DATA_PATH

NUMERIC_COLUMNS = ["vote_count", "revenue", "budget", "runtime"]
REQUIRED_COLUMNS = {"status", "release_date", *NUMERIC_COLUMNS}
COLUMNS_TO_DROP = [
    "backdrop_path",
    "homepage",
    "poster_path",
    "id",
    "imdb_id",
    "tagline",
    "overview",
]


def load_raw_data(data_path: str | Path) -> pd.DataFrame:
    """Read the CSV and identify a Git LFS pointer before parsing."""
    with Path(data_path).open("rb") as source:
        if source.read(42).startswith(b"version https://git-lfs.github.com/spec/v1"):
            raise ValueError(
                "TMDB input is a Git LFS pointer. Obtain the actual CSV from its source."
            )
    return pd.read_csv(data_path)


def validate_required_columns(df: pd.DataFrame) -> None:
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise ValueError(f"The dataset is missing required columns: {sorted(missing)}")


def clean_tmdb_data(df: pd.DataFrame) -> pd.DataFrame:
    """Keep released films with a usable date and finite positive numeric fields."""
    validate_required_columns(df)
    movies = df.loc[df["status"].eq("Released")].copy()
    movies["release_date"] = pd.to_datetime(movies["release_date"], errors="coerce")
    for column in NUMERIC_COLUMNS:
        movies[column] = pd.to_numeric(movies[column], errors="coerce")
    numeric = movies[NUMERIC_COLUMNS]
    valid = numeric.gt(0).all(axis=1) & np.isfinite(numeric).all(axis=1)
    return (
        movies.loc[valid & movies["release_date"].notna()]
        .drop(columns=COLUMNS_TO_DROP, errors="ignore")
        .reset_index(drop=True)
    )


def load_and_clean_data(data_path: str | Path = DATA_PATH) -> pd.DataFrame:
    return clean_tmdb_data(load_raw_data(data_path))


def label_revenue(df: pd.DataFrame, threshold: float) -> pd.Series:
    """Apply a fixed training-derived revenue threshold to any split."""
    return df["revenue"].gt(threshold).astype(int).rename("high_revenue")
