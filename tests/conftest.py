import pytest

from app import main
from src import predict
from tests.model_fixture import create_artifacts


@pytest.fixture
def artifact_path(tmp_path, monkeypatch):
    for module in (main, predict):
        for name in (
            "MODEL_PATH",
            "PREPROCESSING_PATH",
            "FEATURE_COLUMNS_PATH",
            "METADATA_PATH",
        ):
            if hasattr(module, name):
                filename = getattr(module, name).name
                monkeypatch.setattr(module, name, tmp_path / filename)
    monkeypatch.setattr(predict, "MODELS_DIR", tmp_path)
    predict.load_model.cache_clear()
    predict.load_model_metadata.cache_clear()
    yield tmp_path
    predict.load_model.cache_clear()
    predict.load_model_metadata.cache_clear()


@pytest.fixture
def trained_artifacts(artifact_path):
    return create_artifacts(artifact_path)
