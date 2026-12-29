# Implementation and verification record

| Area | Observed outcome | Evidence |
|---|---|---|
| TMDB training | Two runs on publisher snapshot 442 produced identical partitions, training-only threshold, validation metrics, test metrics and quality gates. The 2,292-film holdout reached 0.9537043 ROC-AUC and 0.8161094 F1. | [Evaluation receipt](evidence/evaluation.json) |
| Registry | A SQLite-backed MLflow registry recorded and promoted versions 1 and 2, rolled back to version 1 and exported a checksum-pinned bundle. A fixture with insufficient holdout rows was prevented from promotion. | [Registry operations](evidence/evaluation.json) |
| API | Live Uvicorn used exported version 1. Single and batch results matched, readiness reported the same version, and Prometheus exposition contained request and model metrics. Tests cover invalid, absent and corrupted inputs/artifacts. | [API receipt](evidence/api.json) |
| Data drift and model quality | The identical-window control found no drift, and a 30× budget change flagged only budget. The labelled historical replay scored 1,500 test releases and reached 0.9538 ROC-AUC. | [Evidently and labelled replay receipt](evidence/drift.json) |
| Native workload | Locust drove 15 users for 35 seconds through one loopback Uvicorn process using the genuine release. There were 475 HTTP requests, zero failures, and 13.63 requests per second. P50/P95/P99 were 1,000/1,400/1,700 ms. | [Locust summary](evidence/local-load.json) |
| AWS IaC | `terraform fmt`, provider initialization, `validate` and both mock-provider plans passed. An AWS-backed plan stopped at missing credentials. No AWS resources were created. | [Terraform tests](../infra/aws/tests/topology.tftest.hcl) · [AWS guide](aws.md) |

## Security and verification scope

- The API image uses Python 3.12 and a non-root identity. The registry export is checked against an independently supplied manifest digest and version when configured. Load serialized objects only from a trusted source. Windows or other non-Linux artifacts should be produced and tested for the target runtime.
- The dependency audit found [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) in Pillow, pulled in by the full MLflow UI dependency chain. The training group uses MLflow’s registry and tracking client with SQLite support and omits the unused visualization stack. The historical UI screenshot remains in the repository.
- Kubernetes production behavior depends on an enforced network policy, access controls and TLS provided by the target environment. The fixture Helm deployment and historical Locust workload demonstrate reproducibility with specific settings and do not establish capacity for other environments.
- The reference/test dataset is a single vendor snapshot. No pre-release feature history or fresh production labels are available. Label replay, input drift, and prediction probability answer different questions. [Methodology](model-evaluation.md)
