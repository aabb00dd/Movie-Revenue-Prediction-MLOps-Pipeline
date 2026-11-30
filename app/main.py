"""FastAPI interface for movie revenue inference."""

import logging
from datetime import date

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src.config import (
    FEATURE_COLUMNS_PATH,
    METADATA_PATH,
    MODEL_PATH,
    PREPROCESSING_PATH,
)
from src.predict import Prediction, predict_movie_revenue

LOGGER = logging.getLogger(__name__)
app = FastAPI(
    title="Movie Revenue Prediction API",
    description="Predict high or low revenue from structured TMDB-style metadata.",
    version="1.0.0",
)


class MovieInput(BaseModel):
    budget: float = Field(ge=0, allow_inf_nan=False, examples=[50_000_000])
    runtime: float = Field(gt=0, allow_inf_nan=False, examples=[120])
    release_date: date = Field(examples=["2026-07-10"])
    adult: bool = False
    original_language: str = "en"
    genres: list[str] = Field(default_factory=list, examples=[["action", "adventure"]])
    production_companies: list[str] = Field(default_factory=list)
    spoken_languages: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    production_countries: list[str] = Field(default_factory=list)


class PredictionOutput(BaseModel):
    prediction: str
    prediction_class: int
    high_revenue_probability: float
    target_definition: str
    model: str
    feature_count: int


class HealthOutput(BaseModel):
    status: str
    artifacts: dict[str, bool]
    message: str


@app.exception_handler(RequestValidationError)
async def validation_error(
    _request: Request, error: RequestValidationError
) -> JSONResponse:
    # Preserve the field errors without echoing user input or non-finite numbers.
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
                for item in error.errors()
            ]
        },
    )


@app.get("/health")
def health() -> HealthOutput:
    artifacts = {
        "model": MODEL_PATH.is_file(),
        "preprocessing": PREPROCESSING_PATH.is_file(),
        "feature_columns": FEATURE_COLUMNS_PATH.is_file(),
        "metadata": METADATA_PATH.is_file(),
    }
    ready = artifacts["model"] and artifacts["preprocessing"]
    return HealthOutput(
        status="healthy" if ready else "missing_artifacts",
        artifacts=artifacts,
        message="API is ready for prediction."
        if ready
        else "Model artifacts are unavailable.",
    )


@app.post("/predict", response_model=PredictionOutput)
def predict(movie: MovieInput) -> Prediction:
    try:
        return predict_movie_revenue(movie.model_dump(mode="json"))
    except FileNotFoundError as error:
        raise HTTPException(
            status_code=503, detail="Model artifacts are unavailable."
        ) from error
    except Exception as error:
        LOGGER.exception("Prediction failed")
        raise HTTPException(status_code=500, detail="Prediction failed.") from error
