import pytest

from src import predict
from tests.model_fixture import create_artifacts


@pytest.fixture
def artifact_path(tmp_path, monkeypatch):
    monkeypatch.setattr(predict, "MODELS_DIR", tmp_path)
    predict.load_runtime.cache_clear()
    yield tmp_path
    predict.load_runtime.cache_clear()


@pytest.fixture
def trained_artifacts(artifact_path):
    return create_artifacts(artifact_path)
