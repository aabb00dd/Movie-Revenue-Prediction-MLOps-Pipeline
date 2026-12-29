"""Single and batch inference workload with response validation."""

from locust import HttpUser, between, task

MOVIE = {
    "budget": 50_000_000,
    "runtime": 120,
    "release_date": "2026-07-10",
    "genres": ["action"],
}


class MovieUser(HttpUser):
    wait_time = between(0.005, 0.025)

    @task(4)
    def single(self):
        with self.client.post(
            "/predict", json=MOVIE, catch_response=True, timeout=8
        ) as response:
            if response.ok and response.json().get("prediction_class") not in (0, 1):
                response.failure("Invalid prediction")

    @task(1)
    def batch(self):
        with self.client.post(
            "/predict/batch",
            json={"movies": [MOVIE] * 8},
            catch_response=True,
            timeout=8,
        ) as response:
            if response.ok and len(response.json()) != 8:
                response.failure("Incorrect batch length")
