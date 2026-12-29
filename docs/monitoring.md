# Monitoring, labelled replay and drift

Prometheus reads the FastAPI endpoint through a ServiceMonitor. Kubernetes state, kubelet usage and request histograms support performance and capacity views. Grafana provisions four dashboards from [the dashboard definitions](../deploy/monitoring/dashboards.py). A separate collector runs Evidently and pushes aggregate window metrics to an internal Pushgateway. Alertmanager groups alerts for latency, API error rate, insufficient available replicas, CPU/memory saturation and detected feature drift.

| Dashboard | Evidence shown |
|---|---|
| API performance | Prediction RPS, P50/P95/P99, error ratio, active requests and successful predictions |
| Kubernetes infrastructure | Running pods, CPU, memory, restarts, actual/desired and HPA replica counts |
| Model and input monitoring | Predicted classes and score distribution, budget and runtime histograms, missing optional inputs, drift and active model version |
| Labelled model quality | ROC-AUC, F1, precision, recall and labelled cohort size by classifier and source |

## Dashboard captures

These are browser captures of Grafana 12.4.0 populated by Prometheus. Request and input charts use a local capture with the real registered release v1 and a short series of single and batch requests. The workload includes deliberate invalid inputs to show the error series. The drift panel uses the controlled budget-shift experiment. The quality chart uses labelled results from the later TMDB cohort. The [capture receipt](evidence/grafana-capture.json) records the source window and series counts.

- [API performance](screenshots/grafana-api-performance.png)
- [Model and input monitoring](screenshots/grafana-model-monitoring.png)
- [Labelled model quality](screenshots/grafana-labelled-quality.png)

The Kubernetes dashboard and its live metrics were verified separately in the [completed kind run](evidence/kind-final.json).

## In-cluster monitoring

The [kind experiment script](../.github/scripts/kind-verify.sh) provisions kube-prometheus-stack, creates a per-run admin secret, installs Pushgateway and labels the dashboard ConfigMap for Grafana discovery. It uses port forwarding for Prometheus, Grafana and Alertmanager verification. Keep monitoring Services internal. The portfolio profile uses Alertmanager's API for evidence and has no external webhook destination.

The Pushgateway endpoint accepts experiment metrics from the isolated namespace. For shared use, restrict who can write to it and isolate scraped model and customer telemetry. The drift rule checks that its most recent push is under one hour old. Missing windows remain a separate operational condition.

## Run a historical replay and drift test

`experiments.replay` checks the source SHA and target threshold before scoring 1,500 historical test releases with the exported model. It outputs local CSVs for the reference, comparison window and labelled probabilities. The monitor has a separate lock because Evidently 0.7 needs pandas 2 while the existing ML environment uses pandas 3.

```sh
export MOVIE_MODELS_DIR="$PWD/models/release-1"
export MOVIE_MODEL_VERSION=1
uv run --locked --group train python -m experiments.replay \
  --data data/raw/TMDB_movie_dataset_v11.csv \
  --evaluation docs/evidence/evaluation.json --out reports/replay
uv --directory deploy/monitoring sync --locked
uv --directory deploy/monitoring run --locked python drift.py \
  --reference "$PWD/reports/replay/reference.csv" \
  --current "$PWD/reports/replay/current.csv" \
  --labelled-predictions "$PWD/reports/replay/labelled-predictions.csv" \
  --evaluation "$PWD/docs/evidence/evaluation.json" \
  --model-version 1 --out "$PWD/reports/drift"
```

Add `--simulate-shift` to multiply current budgets by 30, or add `--pushgateway http://127.0.0.1:19091` while the internal service is port-forwarded. Default feature tests are two-sample Kolmogorov–Smirnov at α = 0.01. Any one of the three changed distributions sets the overall default indicator. These are monitoring signals. Large sample sizes and correlated inputs affect test interpretation.

The same-window control passed without drift. Multiplying budgets by 30 flagged budget alone. The chronological train/test comparison also found natural differences in budget, runtime and release year. That last result is expected because the comparison windows cover different release periods. The actual 1,500 labelled historical predictions gave ROC-AUC 0.9538 and F1 0.8156. Prediction probability telemetry carries no ground-truth label. [Machine-readable evidence](evidence/drift.json)

Review drift alongside independently measured quality. Run `--compare-champion` to compare a retrained candidate with the current champion on a common, later labelled holdout. The [retraining protocol and observed result](model-evaluation.md#evaluate-a-candidate-on-later-labels) document the gates and alias status. Training does not move the `champion` alias.
