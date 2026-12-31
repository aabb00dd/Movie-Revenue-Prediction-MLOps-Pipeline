import json
from datetime import date

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from src.data import clean_tmdb_data, load_raw_data
from src.train import Protocol, prepare_splits, quality_gate, split_movies


def test_future_revenue_does_not_define_target_or_move_date_boundary():
    movies = pd.DataFrame(
        {
            "revenue": [10, 100] * 10,
            "release_date": pd.date_range("2020-01-01", periods=10).repeat(2),
        }
    )
    splits, threshold = split_movies(movies.sample(frac=1, random_state=42))
    mutated = movies.copy()
    mutated.loc[splits["test"].index, "revenue"] *= 3
    changed, second_threshold = split_movies(mutated)
    assert threshold == second_threshold == 55
    for left, right in (("train", "validation"), ("validation", "test")):
        assert splits[left]["release_date"].max() < splits[right]["release_date"].min()
    assert_frame_equal(splits["train"].sort_index(), changed["train"].sort_index())
    assert set(splits["test"].index) == set(changed["test"].index)


def test_cleaning_filters_invalid_and_duplicates_without_vote_condition():
    valid = {
        "status": "Released",
        "release_date": "2025-01-01",
        "revenue": "30",
        "budget": "10",
        "runtime": "90",
        "genres": None,
    }
    rows = [valid, {**valid, "budget": "inf"}, {**valid, "id": 2}, {**valid, "id": 2}]
    movies = clean_tmdb_data(pd.DataFrame(rows))
    assert len(movies) == 1
    assert movies.iloc[0]["revenue"] == 30
    assert "high_revenue" not in movies


def test_pointer_returns_actionable_error(tmp_path):
    pointer = tmp_path / "movies.csv"
    pointer.write_text("version https://git-lfs.github.com/spec/v1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Git LFS pointer"):
        load_raw_data(pointer)


def test_training_rejects_future_observation_date(tmp_path):
    with pytest.raises(ValueError, match="observation date cannot be in the future"):
        prepare_splits(tmp_path / "not-needed.csv", Protocol(observed_through=date.max))


def test_quality_gate_rejects_small_or_weak_candidates():
    candidate = {"roc_auc": 0.81, "f1": 0.71}
    dummy = {"roc_auc": 0.5}
    assert all(quality_gate(Protocol(), 200, candidate, dummy).values())
    assert not all(quality_gate(Protocol(), 99, candidate, dummy).values())
    assert not all(
        quality_gate(Protocol(), 200, {**candidate, "f1": 0}, dummy).values()
    )
    checks = quality_gate(
        Protocol(), 200, candidate, dummy, {"roc_auc": 0.9, "f1": 0.8}
    )
    assert (
        not checks["incumbent_auc_tolerance"] and not checks["incumbent_f1_tolerance"]
    )


def test_training_writes_metrics_and_registers_a_local_model(tmp_path, monkeypatch):
    from src import predict, registry, train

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
                "release_date": f"2023-01-{index + 1:02d}",
                "revenue": 1000 if index % 2 else 100,
                "budget": 500 if index % 2 else 50,
                "runtime": 90,
                "keywords": "post-release tag",
                "vote_average": 10 if index % 2 else 0,
            }
            for index in range(25)
        ]
    ).to_csv(data, index=False)

    models = tmp_path / "models"
    result = train.train(
        data, models, protocol=Protocol(observed_through=date(2025, 1, 1))
    )
    assert (models / "revenue_model.joblib").is_file()
    assert (models / "preprocessing.joblib").is_file()
    metadata = json.loads((models / "model_metadata.json").read_text())
    assert metadata == result
    assert metadata["splits"]["train"]["rows"] == 15
    assert metadata["splits"]["test"]["rows"] == 5
    assert not metadata["quality_gate_passed"]
    assert set(metadata["feature_inputs"]) == {"release_date", "budget", "runtime"}
    assert set(metadata["test"]) == {"dummy_prior", "logistic", metadata["candidate"]}
    client = train.mlflow.tracking.MlflowClient()
    registered = client.get_model_version(train.MODEL_NAME, result["model_version"])
    assert registered.run_id == metadata["run_id"]
    assert registered.tags["quality_gate_passed"] == "false"
    assert registered.aliases == []
    with pytest.raises(ValueError, match="quality gate"):
        registry.promote(client, train.MODEL_NAME, result["model_version"])

    release_dir = tmp_path / "release"
    release = registry.export(
        client, train.MODEL_NAME, result["model_version"], release_dir
    )
    monkeypatch.setattr(predict, "MODELS_DIR", release_dir)
    monkeypatch.setenv("MOVIE_MODEL_VERSION", release["version"])
    monkeypatch.setenv("MOVIE_MANIFEST_SHA256", release["manifest_sha256"])
    predict.load_runtime.cache_clear()
    try:
        assert predict.load_runtime().version == release["version"]
        predict.load_runtime.cache_clear()
        (release_dir / "preprocessing.joblib").write_bytes(b"corrupt")
        with pytest.raises(ValueError, match="checksum mismatch"):
            predict.load_runtime()
    finally:
        predict.load_runtime.cache_clear()


def test_retraining_compares_new_labels_and_requires_explicit_promotion(
    tmp_path, monkeypatch
):
    from src import registry, train

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        train, "MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'registry.db'}"
    )
    dates = pd.date_range("2020-01-01", "2022-05-01", freq="9D")
    rows = pd.DataFrame(
        [
            {
                "status": "Released",
                "release_date": day.date(),
                "revenue": 1000 if index % 2 else 100,
                "budget": 400 if index % 2 else 50,
                "runtime": 90,
            }
            for index, day in enumerate(dates)
        ]
    )
    first, updated = tmp_path / "first.csv", tmp_path / "updated.csv"
    rows.loc[rows["release_date"] <= date(2020, 12, 31)].to_csv(first, index=False)
    rows.to_csv(updated, index=False)
    initial = train.train(
        first,
        tmp_path / "v1",
        protocol=Protocol(
            observed_through=date(2021, 1, 1), label_lag_days=0, min_test_rows=5
        ),
    )
    client = train.mlflow.tracking.MlflowClient()
    version = initial["model_version"]
    registry.promote(client, train.MODEL_NAME, version)
    protocol = Protocol(
        observed_through=date(2022, 6, 1), label_lag_days=0, min_test_rows=5
    )
    with pytest.raises(ValueError, match="refreshed publisher snapshot"):
        train.train(
            first, tmp_path / "unchanged", protocol=protocol, compare_champion=True
        )
    naive = train.train(updated, tmp_path / "initial-only", protocol=protocol)
    assert naive["quality_gate_passed"]
    with pytest.raises(ValueError, match="current champion"):
        registry.promote(client, train.MODEL_NAME, naive["model_version"])

    candidate = train.train(
        updated, tmp_path / "retrained", protocol=protocol, compare_champion=True
    )
    assert candidate["quality_gate_passed"]
    assert candidate["incumbent"]["version"] == version
    assert candidate["revenue_median_threshold"] == initial["revenue_median_threshold"]
    assert (
        candidate["splits"]["test"]["first_release"]
        > initial["source"]["mature_through"]
    )
    assert (
        candidate["splits"]["validation"]["last_release"]
        <= initial["source"]["mature_through"]
    )
    assert "incumbent" in candidate["test"]
    assert registry.current_version(client, train.MODEL_NAME) == version
    registry.promote(client, train.MODEL_NAME, candidate["model_version"])
    registry.promote(client, train.MODEL_NAME, version, rollback=True)
    assert registry.current_version(client, train.MODEL_NAME) == version
