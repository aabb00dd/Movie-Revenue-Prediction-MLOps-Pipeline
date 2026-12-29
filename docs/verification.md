# Implementation and verification record

| Area | Observed outcome | Evidence |
|---|---|---|
| TMDB training | Two runs on publisher snapshot 442 produced identical partitions, training-only threshold, validation metrics, test metrics and quality gates. The 2,292-film holdout reached 0.9537043 ROC-AUC and 0.8161094 F1. | [Evaluation receipt](evidence/evaluation.json) |
| Registry | A SQLite-backed MLflow registry recorded and promoted versions 1 and 2, rolled back to version 1 and exported a checksum-pinned bundle. A fixture with insufficient holdout rows was prevented from promotion. | [Registry operations](evidence/evaluation.json) |
| API | Live Uvicorn used exported version 1. Single and batch results matched, readiness reported the same version, and Prometheus exposition contained request and model metrics. Tests cover invalid, absent and corrupted inputs/artifacts. | [API receipt](evidence/api.json) |
| Data drift and model quality | The identical-window control found no drift, and a 30× budget change flagged only budget. The labelled historical replay scored 1,500 test releases and reached 0.9538 ROC-AUC. | [Evidently and labelled replay receipt](evidence/drift.json) |
| Native workload | Locust drove 15 users for 35 seconds through one loopback Uvicorn process using the genuine release. There were 475 HTTP requests, zero failures, and 13.63 requests per second. P50/P95/P99 were 1,000/1,400/1,700 ms. | [Locust summary](evidence/local-load.json) |
| Retraining | On 782 later releases, the candidate scored 0.9214 ROC-AUC and 0.6977 F1 versus 0.8715 and 0.6000 for the incumbent. Both used the same target. Candidate v4 passed the gate and the champion alias stayed at v1. | [Later-label evidence](evidence/later-labelled-retraining.json) |
| Kubernetes | The completed kind run measured fixed-replica loads, replaced a pod in 6.44 seconds and scaled from one to four replicas. It deployed `fixture-2`, rejected an invalid version and restored `fixture-2` in 13.03 seconds. Both Helm releases and the entire disposable cluster were removed. | [Completed run](https://github.com/aabb00dd/Movie-Revenue-Prediction-MLOps-Pipeline/actions/runs/52528392981) · [Results and resource samples](evidence/kind-final.json) · [Cleanup log](evidence/kind-cleanup-log.txt) |
| Observability | The rendered rule tests exercised all five alert types. Four Grafana dashboards were provisioned and live metric queries returned data. Alertmanager received the drift and replica-availability alerts. | [Alert rule tests](../deploy/monitoring/alert-rules.test.yml) · [Hosted monitoring evidence](evidence/kind-final.json) |
| AWS IaC | `terraform fmt`, provider initialization, `validate`, three mock-provider plans and the S3 Helm profile passed. An AWS-backed plan stopped at missing credentials. No AWS resources were created. | [Terraform tests](../infra/aws/tests/topology.tftest.hcl) · [AWS guide](aws.md) |
| Live AWS deployment | The project owner reports a successful deployment. The owner retained no cloud receipts. | [Owner-reported deployment](aws.md#deployment-record) |

## Acceptance checks

| Check | Status |
|---|---|
| Full training, reproducibility, registry and retraining workflow | Original publisher-snapshot metrics reproduced. Later-label comparator evaluated both models on the same labels, registered the candidate and retained the incumbent alias. Unit and integration tests passed. |
| Docker, container security and GitHub Actions | Image built and served real fixture HTTP requests. Locked Python dependency audits, CodeQL and the image scan passed under their configured scopes. Publishing is gated to `main` or an authorized manual AWS job. |
| Helm install, probes, revision rollout, recovery and removal | Live kind workflow verified the probes and deliberate invalid-version recovery, removed both releases and deleted the kind cluster. |
| Prometheus, Grafana and Alertmanager | Metric queries returned live data, four dashboards were provisioned and Grafana rendered three current captures. All five alert rules passed sample-based `promtool` tests. Drift and replica-availability alerts were observed in the live Alertmanager API. |
| Evidently and reliability measurements | Same-window control and budget shift verified with recorded inputs. Native and kind workloads recorded throughput, errors and latency. Hosted runs also recorded resource samples, HPA state and recovery times. |
| AWS plan, deployment and cleanup | Mock plans and the AWS Helm profile passed. The project owner reports a successful live AWS deployment. Its exact configuration, live inference, teardown and final charges remain unverified. |

## Security and verification scope

- The API image uses Python 3.12 and a non-root identity. The registry export is checked against an independently supplied manifest digest and version when configured. Load serialized objects only from a trusted source. Windows or other non-Linux artifacts should be produced and tested for the target runtime.
- The dependency audit found [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) in Pillow, pulled in by the full MLflow UI dependency chain. The training group uses MLflow’s registry and tracking client with SQLite support and omits the unused visualization stack. The historical UI screenshot remains in the repository.
- Kubernetes production behavior depends on an enforced network policy, access controls and TLS provided by the target environment. The fixture Helm deployment and historical Locust workload demonstrate reproducibility with specific settings and do not establish capacity for other environments.
- The reference/test dataset is a single vendor snapshot. No pre-release feature history or fresh production labels are available. Label replay, input drift, and prediction probability answer different questions. [Methodology](model-evaluation.md)
- The completed run verified the Helm cleanup order after an earlier run timed out on monitoring finalizers. It deletes the Prometheus and Alertmanager custom resources while their operator is still running and then removes the Helm release. [Earlier rollout evidence](evidence/kind-reliability.json)
