# Chronological movie revenue evaluation

The model estimates whether a film's recorded nominal USD revenue exceeds the median **from the training releases**. The reproduced threshold was **US$12,534,817**. The classification probability cutoff was fixed at 0.5. This is a per-title revenue tier for films with disclosed budget and gross. Profit, causal effects, and revenue forecasts in dollars are outside its scope.

## Data and method

- The source is Kaggle dataset version **442**, dated January 4, 2025, published by [Asaniczka](https://www.kaggle.com/datasets/asaniczka/tmdb-movies-dataset-2023-930k-movies/versions/442). The CSV is named `TMDB_movie_dataset_v11.csv`. The verified SHA-256 is `be7a14224d9e0a4aba285ce0b9ab6bf2317afac3572aaf845e94daeef69bf524`. The repository archive points to a different file hash, so this run is explicitly based on the pinned publisher snapshot.
- There were 1,156,441 source rows. Filtering to released films with a usable release date and positive finite budget, runtime and recorded gross, and removing ambiguous duplicated IDs, left 11,674 rows. A 365-day follow-up rule excluded 214 recent titles. Vote count no longer determines eligibility.
- Whole release dates separate approximately 60% training, 20% validation and 20% test. The scaler, vocabularies and median target use training only. Depth 3 and depth 6 XGBoost candidates are ranked on validation ROC-AUC. The selected candidate and two baselines are evaluated on the fixed test set.
- The new candidate excludes revenue, rating, vote count, popularity, keywords and release status as prediction inputs. Release year/month, budget, runtime, content rating flag, languages, genres, companies and countries come from release metadata. The snapshot can contain later edits to these fields. The follow-up rule does not establish label availability on a historical cutoff date, and nominal thresholds are sensitive to year and geography. Dataset coverage is incomplete and conditioned on revenue disclosure.

| Partition | Release period | Rows | High revenue |
|---|---|---:|---:|
| Train | 1898-03-10 to 2011-10-03 | 6,875 | 3,437 |
| Validation | 2011-10-06 to 2017-10-06 | 2,293 | 1,013 |
| Test | 2017-10-07 to 2024-01-05 | 2,292 | 661 |

## Held-out results

| Classifier | Accuracy | ROC-AUC | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|
| Class-prior baseline | 0.712 | 0.500 | 0.000 | 0.000 | 0.000 |
| Logistic regression | 0.870 | 0.932 | 0.760 | 0.800 | 0.780 |
| XGBoost, validation-selected depth 6 | **0.894** | **0.954** | **0.820** | **0.812** | **0.816** |

The candidate passed the minimum holdout size, ROC-AUC and F1 gates and exceeded class-prior ROC-AUC by more than five percentage points. Two executions with the same snapshot and seed produced identical partition counts, label threshold, validation metrics, test metrics and gate decisions. The historical random-split metrics in the [original report](../report.pdf) and [MLflow screenshot](../images/mlflow_metrics.png) used different target and split definitions. [Evaluation and registry receipt](evidence/evaluation.json)

## Reproduce training and deploy a release

```sh
export UV_CACHE_DIR="$PWD/.cache/uv"
export MLFLOW_TRACKING_URI="sqlite:///$PWD/mlflow.db"
uv sync --locked --group train
uv run --locked --group train python -m src.train \
  --data data/raw/TMDB_movie_dataset_v11.csv --observed-through 2025-01-04 \
  --models models/candidate-1
uv run --locked --group train python -m src.registry promote 1
uv run --locked --group train python -m src.registry export champion --out models/release-1
```

The command returns the registry version and manifest SHA-256. Pass both to inference through `MOVIE_MODEL_VERSION` and `MOVIE_MANIFEST_SHA256`, and mount the release directory read-only through `MOVIE_MODELS_DIR`. Each running deployment pins an immutable release. Alias changes have no effect on a running pod until deployment. Use `src.registry rollback <previously-promoted-version>` and redeploy its release. Operate aliases from a single release process. The model bundle contains trusted joblib files and must come from the controlled registry and artifact store. A checksum pinned independently of the bundle detects tampering.

## Evaluate a candidate on later labels

Retraining keeps the champion's original revenue threshold so the models predict the same outcome. The candidate fits only on releases at or before the champion's label-maturity cutoff. Model selection uses an earlier validation partition, and the champion and candidate score the same later holdout using their own preprocessing. Training rejects the same input hash and requires a dated refreshed snapshot. New candidates remain unaliased. Manual promotion requires a passing receipt tied to the current champion, and rollback can restore a version that previously served as champion.

The verified comparison used [Kaggle snapshot 1136](https://www.kaggle.com/datasets/asaniczka/tmdb-movies-dataset-2023-930k-movies/versions/1136) with SHA-256 `fa5d1662a3342a5b33f9b07e852b2e7abebe4917b1a58cfded958489d03e92ef`. The later holdout contained **782 releases**, from January 6, 2024 through December 27, 2025, including 23 positives (2.9%).

| Model on the same later holdout | ROC-AUC | F1 | Precision | Recall |
|---|---:|---:|---:|---:|
| Incumbent v1 | 0.8715 | 0.6000 | 0.7059 | 0.5217 |
| Retrained candidate v4 | 0.9214 | 0.6977 | 0.7500 | 0.6522 |

The candidate passed the minimum holdout and metric requirements and the configured maximum losses against the incumbent (0.02 AUC and 0.03 F1). Only 23 releases cleared the revenue threshold, so the precision, recall and F1 comparisons are sensitive to individual outcomes. Version 1 remained `champion`. The promoted-version and stale-candidate paths are exercised with test fixtures. [Later-label evaluation and alias receipt](evidence/later-labelled-retraining.json)

```sh
uv run --locked --group train python -m src.train \
  --data data/raw/tmdb-version-1136.csv --observed-through 2026-12-29 \
  --models models/later-candidate --compare-champion
```

Use the registered version ID printed by training after reviewing the comparison. The `promote` command refuses a candidate compared against an earlier champion when a different model holds that alias.
