import pandas as pd
import pytest
from sklearn.model_selection import train_test_split

from src.data import clean_tmdb_data, load_raw_data
from src.train import RANDOM_SEED, TEST_SIZE, split_movies


def test_holdout_revenue_does_not_define_target():
    movies = pd.DataFrame({"revenue": range(1, 21)})
    _, holdout = train_test_split(movies, test_size=TEST_SIZE, random_state=RANDOM_SEED)
    movies.loc[holdout.index, "revenue"] = 1000

    train, test, threshold = split_movies(movies)
    assert set(train.index).isdisjoint(test.index)
    assert threshold == train["revenue"].median()
    assert threshold != movies["revenue"].median()
    assert test["high_revenue"].eq(1).all()
    assert train["high_revenue"].eq(train["revenue"].gt(threshold)).all()


def test_cleaning_filters_invalid_numeric_input_and_keeps_optional_missing_fields():
    valid = {
        "status": "Released",
        "release_date": "2025-01-01",
        "revenue": "30",
        "budget": "10",
        "runtime": "90",
        "vote_count": "3",
        "genres": None,
    }
    movies = clean_tmdb_data(pd.DataFrame([valid, {**valid, "budget": "inf"}]))
    assert len(movies) == 1
    assert movies.iloc[0]["revenue"] == 30
    assert "high_revenue" not in movies


def test_pointer_returns_actionable_error(tmp_path):
    pointer = tmp_path / "movies.csv"
    pointer.write_text("version https://git-lfs.github.com/spec/v1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Git LFS pointer"):
        load_raw_data(pointer)


def test_training_writes_metrics_and_tracks_a_local_run(tmp_path, monkeypatch):
    import json

    from src import train

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        train, "MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'tracking.db'}"
    )
    train.mlflow.set_tracking_uri(train.MLFLOW_TRACKING_URI)
    train.mlflow.create_experiment(
        train.EXPERIMENT_NAME, artifact_location=(tmp_path / "runs").as_uri()
    )
    data = tmp_path / "movies.csv"
    pd.DataFrame(
        [
            {
                "status": "Released",
                "release_date": "2025-01-01",
                "revenue": index * 100,
                "budget": index * 10,
                "runtime": "90",
                "vote_count": "3",
            }
            for index in range(1, 41)
        ]
    ).to_csv(data, index=False)

    models = tmp_path / "models"
    train.train(data, models)

    assert (models / "revenue_model.joblib").is_file()
    assert (models / "preprocessing.joblib").is_file()
    metadata = json.loads((models / "model_metadata.json").read_text())
    assert metadata["train_rows"] == 32
    assert metadata["test_rows"] == 8
    assert "majority_baseline_accuracy" in metadata["metrics"]
    runs = train.mlflow.search_runs(experiment_names=[train.EXPERIMENT_NAME])
    assert len(runs) == 1
    assert runs.iloc[0]["metrics.roc_auc"] == metadata["metrics"]["roc_auc"]
