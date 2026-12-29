"""Validated single and batch inference with operational telemetry."""

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import date
from time import perf_counter
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel, ConfigDict, Field

from src import predict as serving
from src.predict import Prediction

LOGGER = logging.getLogger("uvicorn.error")
REQUESTS = Counter(
    "movie_http_requests", "Completed HTTP requests", ["route", "status"]
)
LATENCY = Histogram(
    "movie_http_request_duration_seconds",
    "HTTP request duration",
    ["route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5),
)
ACTIVE = Gauge("movie_http_active_requests", "HTTP requests in flight")
SUCCESSFUL = Counter(
    "movie_predictions", "Successful predictions", ["version", "class"]
)
SCORES = Histogram(
    "movie_high_revenue_probability",
    "Model scores for valid requests",
    ["version"],
    buckets=(0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 1),
)
BUDGET = Histogram(
    "movie_request_budget_usd",
    "Declared budgets in USD",
    buckets=(10_000, 100_000, 1e6, 1e7, 5e7, 1e8, 5e8),
)
RUNTIME = Histogram(
    "movie_request_runtime_minutes",
    "Declared runtime",
    buckets=(30, 60, 90, 120, 150, 180, 240),
)
MISSING = Counter(
    "movie_missing_input", "Absent or empty optional movie attributes", ["field"]
)
VERSION = Gauge("movie_model_info", "Currently loaded model release", ["version"])
app = FastAPI(title="Movie Revenue Prediction API", version="2.0.0")

Category = Annotated[str, Field(min_length=1, max_length=160)]
Categories = Annotated[list[Category], Field(max_length=100)]
OPTIONAL_FIELDS = (
    "genres",
    "production_companies",
    "spoken_languages",
    "production_countries",
    "original_language",
)


class MovieInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget: float = Field(ge=0, le=1e12, allow_inf_nan=False, examples=[50_000_000])
    runtime: float = Field(gt=0, le=10_000, allow_inf_nan=False, examples=[120])
    release_date: date = Field(
        examples=["2026-07-10"], ge=date(1870, 1, 1), le=date(2100, 12, 31)
    )
    adult: bool = False
    original_language: str = Field(default="en", min_length=2, max_length=12)
    genres: Categories = Field(default_factory=list, examples=[["action", "adventure"]])
    production_companies: Categories = Field(default_factory=list)
    spoken_languages: Categories = Field(default_factory=list)
    keywords: Categories = Field(default_factory=list)
    production_countries: Categories = Field(default_factory=list)


class PredictionOutput(BaseModel):
    prediction: str
    prediction_class: int
    high_revenue_probability: float = Field(ge=0, le=1)
    target_definition: str
    model: str
    feature_count: int
    model_version: str


class BatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    movies: list[MovieInput] = Field(min_length=1, max_length=64)


@app.middleware("http")
async def record_requests(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if request.url.path == "/metrics":
        return await call_next(request)
    started = perf_counter()
    status = 500
    with ACTIVE.track_inprogress():
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            elapsed = perf_counter() - started
            REQUESTS.labels(route, str(status)).inc()
            LATENCY.labels(route).observe(elapsed)
            if route not in {"/livez", "/readyz"} or status >= 400:
                LOGGER.info(
                    json.dumps(
                        {
                            "event": "http_request",
                            "route": route,
                            "status": status,
                            "latency_ms": round(elapsed * 1000, 2),
                        }
                    )
                )


@app.exception_handler(RequestValidationError)
async def validation_error(
    _request: Request, error: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {
                    "loc": ("body",)
                    if item["type"] == "extra_forbidden"
                    else item["loc"],
                    "msg": item["msg"],
                    "type": item["type"],
                }
                for item in error.errors()
            ]
        },
    )


@app.get("/livez")
def liveness() -> dict[str, str]:
    return {"status": "alive"}


def ready_status() -> dict[str, str]:
    runtime = serving.load_runtime()
    VERSION.labels(runtime.version).set(1)
    return {"status": "healthy", "model_version": runtime.version}


@app.get("/health")
def health() -> dict[str, str]:
    try:
        return ready_status()
    except FileNotFoundError:
        return {
            "status": "missing_artifacts",
            "message": "Model artifacts are unavailable.",
        }
    except Exception:
        return {
            "status": "invalid_artifacts",
            "message": "Model artifacts failed validation.",
        }


@app.get("/readyz")
def readiness() -> JSONResponse:
    status = health()
    return JSONResponse(
        status, status_code=200 if status["status"] == "healthy" else 503
    )


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


def score(movies: list[MovieInput]) -> list[Prediction]:
    try:
        results = serving.predict_movies(
            [movie.model_dump(mode="json") for movie in movies]
        )
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=503, detail="Model artifacts are unavailable."
        ) from error
    except Exception as error:
        LOGGER.error(
            json.dumps(
                {"event": "prediction_failed", "error_type": type(error).__name__}
            )
        )
        raise HTTPException(status_code=500, detail="Prediction failed.") from error
    for movie, result in zip(movies, results, strict=True):
        model_version = result["model_version"]
        VERSION.labels(model_version).set(1)
        SUCCESSFUL.labels(model_version, result["prediction"]).inc()
        SCORES.labels(model_version).observe(result["high_revenue_probability"])
        BUDGET.observe(movie.budget)
        RUNTIME.observe(movie.runtime)
        for field in OPTIONAL_FIELDS:
            if field not in movie.model_fields_set or not getattr(movie, field):
                MISSING.labels(field).inc()
    return results


@app.post("/predict", response_model=PredictionOutput)
def predict(movie: MovieInput) -> Prediction:
    return score([movie])[0]


@app.post("/predict/batch", response_model=list[PredictionOutput])
def predict_batch(batch: BatchInput) -> list[Prediction]:
    return score(batch.movies)
