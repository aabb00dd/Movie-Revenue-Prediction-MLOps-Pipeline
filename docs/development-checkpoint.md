# MLOps upgrade checkpoint

## Baseline and audit

The upgrade starts at `a434743`, on `feature/production-mlops-platform`. The original course report, screenshots, tracked pointer archive, FastAPI interface and separate training dependencies are retained.

| Existing component | Audit result | Upgrade priority |
|---|---|---|
| Revenue target | Existing code already computes the median from its random training partition. The original course evaluation used an earlier target and is historical. | Retain a training-only strict median, use distinct chronological train/validation/test dates, and measure multiple baseline models. |
| Data and features | The ZIP contains a 134-byte pointer. Post-release vote count selects rows. Keywords and other current snapshot fields do not have archived pre-release timestamps. | Retrieve the versioned upstream CSV. Drop the vote selection and keywords from the new candidate. Document the inference cutoff and metadata limitations. |
| Inference | Requests are validated and rejected inputs are redacted. The service loads separate joblib files and checks existence at health time. | Validate one immutable bundle, identify the loaded version, retain compatible response fields, and add batch, readiness and metrics. |
| Models | The baseline tracks one experiment and stores separate files. The serving image is lean. | Add a registry-backed release path, quality gates, explicit model promotion and rollback. |
| CI | The existing image smoke failed on the latest main run. The Docker interpreter is 3.15 while the package declares 3.12. | Match the supported interpreter, extend tests and inspect the hosted workflow after pushing. |
| Operations | No Kubernetes chart, monitoring/drift stack, load harness or Terraform exists yet. | Deliver those after establishing the corrected ML evaluation and serving path. |

## Resume here

1. Review `git status --short --branch` and `git log -5 --oneline` in the Movie Revenue repository. Leave the course results intact.
2. Recover the exact dataset by the instructions in the training documentation. Downloaded data and package caches can be recreated. Keep evaluation and deployment receipts under `docs/evidence/`.
3. Run only the first unverified checkpoint. The intended order is chronological evaluation, model registry and API, local Kubernetes and monitoring, drift and load experiments, then Terraform and final CI.

The Codex app-server allowance lookup returned no five-hour percentage. Preserve verified work in logical Git commits. Never start chargeable AWS resources without separate explicit approval.

## Verified model and API milestone

- Chronological evaluation, the pre-release allowlist, model quality gates, versioned registry export and FastAPI telemetry are implemented.
- Two genuine publisher-snapshot training runs reproduced AUC 0.9537043 and F1 0.8161094. MLflow promoted versions 1 and 2, rolled back to version 1 and exported a checksum-pinned bundle. See `docs/model-evaluation.md` and `docs/evidence/evaluation.json`.
- Fifteen pytest tests passed with the locked training group, including an actual SQLite registry and a failed checksum check. Ruff and mypy passed.
- Resume with the Helm deployment, operational monitoring and experiments. AWS infrastructure requires static validation and separate permission for any paid execution.

## Deployment checkpoint

- The Helm chart, kube-prometheus-stack profile, provisioned Grafana dashboard definitions, Evidently replay and Terraform topology are implemented. The native API, real-model Locust run, historical drift, controlled budget shift and two mock Terraform plans produced evidence. See `docs/verification.md`.
- PR #6 tracks the work. On resume, inspect its current head and Actions runs. Continue from the first failing step in `.github/workflows/platform.yml` or `.github/workflows/ci-cd.yml`; use the `movie-platform-evidence` artifact to preserve completed experiment results.
- Recreate the optional workspace datasets and SQLite artifacts only if absent. For the genuine rerun use Kaggle version 442 and the checksum in `docs/model-evaluation.md`. The previous temporary paths were `/tmp/codex-swift/movie-mlops/data/version-442/` and `/tmp/codex-swift/movie-mlops/actual/`. The tracked JSON receipts are durable.
- AWS credentials were unavailable for a live plan. Do not retry provisioning without verified access and explicit cost approval.

## Recovery and alerting checkpoint

- Hosted run `52525891584` verified live Grafana metric queries and four dashboard UIDs, Alertmanager drift and unavailable-replica alerts, a pinned rolling update, and a 16.17-second rollback after a deliberately invalid release. `docs/evidence/kind-reliability.json` preserves the observed results.
- The application Helm release uninstalled and the disposable kind cluster was deleted. The monitoring-only Helm uninstall exposed operator finalizers. The experiment runner now deletes the monitoring custom resources before uninstalling their operator. Check the latest PR run for the end-to-end cleanup result.
- The full data pipeline also reproduced the same splits, threshold, metrics and gates in the final lean MLflow environment. Continue from the PR's latest GitHub Actions run and the last section of `docs/verification.md`.

## Final evidence checkpoint

- Hosted run `52528392981` passed end to end on `c382ba7`, including both Helm uninstalls and kind deletion. The repository retains the aggregate measurements and original teardown log lines. The follow-up changes add a later-label gate and named Grafana legends, so check the PR's latest validation before review. Existing completed runs do not need to be rerun manually.
- Genuine publisher snapshot 1136 added a holdout of 782 later releases. Candidate v4 passed the gate on that holdout, where v1 remained the registered champion. The comparison and captured Grafana screens use recorded measurements. Sixteen pytest tests and three Terraform mock plans passed locally.
- Five-hour quota was checked again without a returned window percentage. The branch and these receipts are the resume checkpoint. The remaining AWS verification requires a connected AWS identity and explicit approval before provisioning.
