# Movie Revenue Prediction MLOps Pipeline

Predict a movie’s revenue tier from release metadata, evaluate on future-dated releases, and deploy a versioned classifier behind FastAPI. The project extends an original ML course study into a reproducible training, release, observability and deployment workflow. The [course report](report.pdf) preserves the original study and authorship.

## Results

The XGBoost candidate reached **0.954 ROC-AUC**, **0.816 F1**, **0.820 precision** and **0.812 recall** on 2,292 held-out releases. The locked split, training-only revenue median, logistic baseline and reproducibility receipts are in the [model evaluation](docs/model-evaluation.md). Historical course scores used a different protocol.

A retrained candidate reached **0.921 ROC-AUC** and **0.698 F1** on 782 later releases, versus **0.871** and **0.600** for the incumbent on the same labels. It passed the quality gates, and version 1 remained champion. In the successful kind run, three replicas served **339.4 requests/sec**, up from **171.8 requests/sec** with one replica under the same fixture workload. [Retraining comparison](docs/model-evaluation.md#evaluate-a-candidate-on-later-labels) · [Kubernetes measurements](docs/kubernetes.md#experiments)

The project owner reports a successful live AWS deployment. [AWS deployment record](docs/aws.md#deployment-record)

| Stage | Stack | Purpose |
|---|---|---|
| Train and evaluate | Python, Pydantic, pandas, XGBoost, scikit-learn | Chronological holdout, training-only fitted state and quality checks |
| Release | MLflow tracking and registry | Compare runs, promote a gated version, export an immutable bundle, and roll back |
| Serve | FastAPI, Docker, Kubernetes and Helm | Serve one or many predictions with readiness, resource limits and a pinned model |
| Observe | Prometheus, Grafana, Alertmanager, Evidently and Locust | Measure API performance, replay labels, detect drift and test recovery |
| Ship | GitHub Actions, GHCR, Terraform, AWS S3, ECR and optional EC2/K3s | Verify changes and support a short-lived AWS demonstration by approval |

```mermaid
flowchart LR
    A["Pinned TMDB publisher CSV"] --> B["Chronological train / validation / test"]
    B --> C["Train-only preprocessing and target"]
    C --> D["XGBoost and baselines"]
    D --> E["MLflow runs and model registry"]
    E --> Q["Offline evaluation and quality gates"]
    N["Later publisher snapshot"] --> T["Same-target comparison with champion"]
    E --> T --> Q
    Q --> F["Manual promotion or verified rollback"]
    F --> G["Versioned release and manifest"]
    G --> H["FastAPI on Kubernetes / Helm"]
    G -. AWS option .-> S3["Private S3"] --> H
    CI["GitHub Actions"] --> I["Verified OCI image / GHCR"] --> H
    I -. approved AWS publish .-> ECR["ECR"] --> H
    H --> P["Prometheus"]
    H --> K["Kubernetes state and resource metrics"] --> P
    P --> V["Grafana dashboards"]
    P --> M["Alertmanager"]
    R["Evidently and verified labelled metrics"] --> W["Pushgateway"] --> P
    M -. operator reviews drift .-> T
    L["Locust"] --> H
```

## Run the model and API

Install Python 3.12 and [uv](https://docs.astral.sh/uv/). Obtain [Kaggle snapshot 442](https://www.kaggle.com/datasets/asaniczka/tmdb-movies-dataset-2023-930k-movies/versions/442) from its publisher and place the CSV in `data/raw/`. The tracked ZIP contains the original Git LFS pointer. It is historical evidence and does not supply the CSV. The [source and checksum](docs/model-evaluation.md#data-and-method) identify the exact tested snapshot.

```sh
uv sync --locked --group train
export MLFLOW_TRACKING_URI="sqlite:///$PWD/mlflow.db"
uv run --locked --group train python -m src.train \
  --observed-through 2025-01-04 --models models/candidate-1
uv run --locked --group train python -m src.registry promote 1
uv run --locked --group train python -m src.registry export champion --out models/release-1
MOVIE_MODELS_DIR="$PWD/models/release-1" MOVIE_MODEL_VERSION=1 \
  uv run --locked --no-dev uvicorn app.main:app
```

```sh
curl -fsS http://127.0.0.1:8000/readyz
curl -fsS http://127.0.0.1:8000/predict \
  -H 'Content-Type: application/json' \
  -d '{"budget":50000000,"runtime":120,"release_date":"2026-07-10","genres":["action"]}'
```

`/predict/batch` accepts `{"movies":[...]}` with up to 64 movies. `/livez` checks the process and `/readyz` checks the loaded bundle. `/metrics` serves request, latency, prediction and input observations. Set `MOVIE_MANIFEST_SHA256` from the registry export before deploying a pinned release. [Live API receipt](docs/evidence/api.json)

## Deploy and operate

- [Kubernetes and Helm](docs/kubernetes.md) covers local deployment, load and reliability checks, rollback and teardown.
- [Monitoring and drift](docs/monitoring.md) covers four provisioned dashboards, labelled replay, alert checks and Evidently reports.
- [AWS and Terraform](docs/aws.md) covers the K3s-on-EC2 design, isolated roles, S3 and ECR, estimated cost, and cleanup. AWS provisioning requires explicit approval.
- [Verification](docs/verification.md) links measured results and distinguishes observed outcomes from remaining checks.

Grafana comparing the incumbent and candidate on the later labelled holdout. The screenshot uses recorded evaluation metrics exposed through Prometheus. [Dashboard captures and verification](docs/monitoring.md#dashboard-captures)

![Grafana panels for ROC-AUC, F1, precision, recall and labelled cohort size](docs/screenshots/grafana-labelled-quality.png)

## Known limitations

Training uses vendor snapshots with incomplete revenue disclosure and potentially revised metadata; its chronological split and 365-day label-maturity rule do not establish historical feature availability. The model predicts a relative nominal-revenue tier only for films with usable budget and gross, not revenue in dollars or profit. Later-label quality results have few positive examples and are sensitive to individual films. Kubernetes measurements apply only to the documented fixture and environment. AWS deployment is owner-reported; its live configuration, inference, cleanup, and final cost are unverified.

## Development

```sh
uv sync --locked --group train --group load
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked --group train pytest
helm lint deploy/helm/movie-api
terraform -chdir=infra/aws init -backend=false
terraform -chdir=infra/aws validate
terraform -chdir=infra/aws test
```

PR checks exercise the container, security scans and an isolated kind cluster. The `main` publication workflow publishes the verified image to GHCR with the source commit tag. The separately gated ECR workflow uses AWS OIDC on manual dispatch. Model artifacts contain trusted serialized objects. Keep the inference API, MLflow and observability endpoints behind access controls before connecting untrusted users. See the [security and verification notes](docs/verification.md).

[Original FastAPI screenshot](images/fastapi_docs.png) · [Historical MLflow screenshot](images/mlflow_metrics.png) · [Repository license](LICENSE.txt). The upstream dataset is separately licensed and attributed to [Asaniczka on Kaggle](https://www.kaggle.com/datasets/asaniczka/tmdb-movies-dataset-2023-930k-movies).
