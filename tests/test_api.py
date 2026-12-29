import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.model_fixture import PAYLOAD

client = TestClient(app)


def test_missing_artifacts_return_safe_response(artifact_path):
    assert client.get("/health").json()["status"] == "missing_artifacts"
    response = client.post("/predict", json=PAYLOAD)
    assert response.status_code == 503
    assert response.json() == {"detail": "Model artifacts are unavailable."}


def test_predict_loads_real_artifacts(trained_artifacts):
    assert client.get("/health").json()["status"] == "healthy"
    response = client.post("/predict", json=PAYLOAD)
    assert response.status_code == 200
    data = response.json()
    assert data["prediction"] == "high_revenue"
    assert data["prediction_class"] == 1
    assert 0.5 <= data["high_revenue_probability"] <= 1
    assert data["feature_count"] == trained_artifacts[2].shape[1]
    assert data["target_definition"] == "test fixture"
    assert data["model_version"] == "local-unregistered"


def test_batch_readiness_and_metrics(trained_artifacts):
    assert client.get("/livez").status_code == 200
    assert client.get("/readyz").json()["model_version"] == "local-unregistered"
    response = client.post("/predict/batch", json={"movies": [PAYLOAD, PAYLOAD]})
    assert response.status_code == 200
    assert response.json()[0] == response.json()[1]
    assert (
        client.post("/predict/batch", json={"movies": [PAYLOAD] * 65}).status_code
        == 422
    )
    scrape = client.get("/metrics").text
    assert 'movie_http_requests_total{route="/predict/batch",status="200"}' in scrape
    assert 'movie_model_info{version="local-unregistered"} 1.0' in scrape


@pytest.mark.parametrize(
    "changes", [{"runtime": 0}, {"budget": -1}, {"release_date": "2026-02-30"}]
)
def test_bad_input(changes):
    assert client.post("/predict", json={**PAYLOAD, **changes}).status_code == 422


def test_non_finite_input_does_not_break_validation():
    response = client.post(
        "/predict",
        content='{"budget":1e309,"runtime":90,"release_date":"2026-01-01"}',
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "budget"]


def test_corrupt_artifacts_do_not_expose_exception(artifact_path):
    (artifact_path / "revenue_model.joblib").write_bytes(b"invalid model")
    response = client.post("/predict", json=PAYLOAD)
    assert response.status_code == 500
    assert response.json() == {"detail": "Prediction failed."}
    assert client.get("/readyz").status_code == 503
