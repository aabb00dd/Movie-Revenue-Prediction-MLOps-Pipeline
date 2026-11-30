# Movie Revenue Prediction MLOps Pipeline

An XGBoost baseline for classifying a released movie's revenue tier from structured TMDB metadata. The repository extends a machine learning course project with reusable training, MLflow tracking, a FastAPI prediction service and a Docker image. See the [course report](report.pdf) for the original study and authorship.

```mermaid
flowchart LR
    CSV["TMDB CSV"] --> Clean["Clean usable released films"]
    Clean --> Split["Seeded train and test split"]
    Split --> Train["Training data"]
    Split --> Test["Held-out data"]
    Train --> Fit["Set revenue threshold and fit preprocessing and XGBoost"]
    Fit --> Eval["Apply training threshold and evaluate held-out data"]
    Test --> Eval
    Eval --> Track["MLflow metrics and artifacts"]
    Fit --> Store["Model and preprocessing files"]
    Store --> API["FastAPI inference"]
    Client["Movie metadata"] --> API
```

## Train with TMDB data

Install Python 3.12 and [uv](https://docs.astral.sh/uv/). Obtain the version 11 CSV of the [TMDB movies dataset](https://www.kaggle.com/datasets/asaniczka/tmdb-movies-dataset-2023-930k-movies) through the publisher and follow its terms. The archived ZIP contains a Git LFS pointer where the CSV would be. Place an authorized copy of the actual CSV at `data/raw/TMDB_movie_dataset_v11.csv`.

```sh
uv sync --locked --group train
uv run --locked --group train python -m src.train
uv run --locked --group train mlflow ui --backend-store-uri sqlite:///mlflow.db
```

Training computes the median revenue, scalers and categorical vocabulary from the training split. It applies the same threshold and features to the holdout, excludes observed revenue from the model inputs, and records accuracy, F1, ROC-AUC and majority-class accuracy. MLflow tracks the run and stores the artifacts. Set `MOVIE_DATA_PATH`, `MOVIE_MODELS_DIR` or `MLFLOW_TRACKING_URI` to override defaults.

## Serve a prediction

After training, start the API and open [interactive API docs](http://127.0.0.1:8000/docs).

```sh
uv run --locked --no-dev uvicorn app.main:app
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/predict \
  -H 'Content-Type: application/json' \
  -d '{"budget":50000000,"runtime":120,"release_date":"2026-07-10","genres":["action"]}'
```

`/health` reports artifact availability. `/predict` returns the class, probability, target definition and feature count. It returns HTTP 422 for invalid input and 503 when required artifacts are missing.

```sh
docker build -t movie-api .
docker run --rm -p 127.0.0.1:8000:8000 \
  --mount "type=bind,source=$PWD/models,target=/app/models,readonly" movie-api
```

The container runs as UID 10001, so the mounted directory and files must be readable by that user. The image contains the API and dependencies. Mount a matched set of trusted training outputs. Joblib deserialization can execute code. Train into a separate directory if an API is running, and restart the API when switching to another artifact set. The API is intended for local use and has no authentication or rate limiting.

![Historical FastAPI interface](images/fastapi_docs.png)

## Historical results and limitations

| Metric | Previously reported XGBoost run |
| --- | ---: |
| Accuracy | 0.823 |
| F1 | 0.825 |
| ROC-AUC | 0.904 |

The [historical MLflow screenshot](images/mlflow_metrics.png) shows an earlier run. The older preprocessing defined labels with the full cleaned data, so these numbers predate the training-only threshold fix. The revised pipeline has been exercised with deterministic fixture data. A new performance estimate requires the actual TMDB CSV. The model predicts a relative revenue class. Selection requires positive budget, revenue, runtime and vote count, and a random split cannot show how well the model transfers to future releases or to titles with missing metadata.

## Development and testing

```sh
uv sync --locked --group train
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked --group train pytest --cov=app --cov=src --cov-report=term-missing
uvx pre-commit install
```

Tests cover preprocessing consistency, holdout separation, local tracking, artifact-backed inference and invalid input. GitHub Actions also builds the container and calls its real HTTP API with fixture artifacts. On pushes to `main`, CI publishes the verified image to GHCR. A separate workflow configures Python CodeQL scanning.

## Repository layout and attribution

- [Training and feature code](src/) and [FastAPI service](app/)
- [Unit and integration tests](tests/) and [CI workflows](.github/workflows/)
- [Original course report](report.pdf) and [repository license](LICENSE.txt). The TMDB dataset has separate terms.
