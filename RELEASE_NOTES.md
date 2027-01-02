# Release notes

## Published release: v1.0.1

[v1.0.1](https://github.com/aabb00dd/Movie-Revenue-Prediction-MLOps-Pipeline/releases/tag/v1.0.1) is the published patch release. It hardens existing input and training validation and pins workflow actions to immutable commits without changing the prediction API or model format.

The published tag retains its original package metadata (1.0.0). This follow-up aligns the source package and lockfile on main with the existing release number, without moving the tag, creating a release, or changing dependencies. The FastAPI/OpenAPI version and Helm appVersion (2.0.0), Helm chart version (0.1.0), and model registry versions are independent and remain unchanged.

### Changes

- Parse a single TMDB category mapping as one category value rather than treating its keys as separate categories.
- Reject an explicitly supplied training observation date later than the current date.
- Add regression tests for both validation behaviors.
- Pin third-party GitHub Actions to immutable commit SHAs while retaining release tags in comments for Dependabot updates.
- Preserve the existing copyright attribution and add `aabb00dd` for 2026.
- Document measured project results, architecture, reproducibility, deployment, and known limitations in the README.

### Verification

Run the repository checks from the development setup:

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

Local verification for this change: all 18 pytest tests passed; Ruff lint and format checks and mypy passed; Helm lint passed. Terraform was unavailable locally. Subsequent [main-branch CI](https://github.com/aabb00dd/Movie-Revenue-Prediction-MLOps-Pipeline/actions/runs/53308299174) passed before the version-alignment change. Verify the alignment through its own pull-request checks. CI additionally audits locked dependencies, builds and smoke-tests the container, scans the image, analyzes Python with CodeQL, and validates the Helm/Kubernetes platform workflow. Results depend on the runner and the configured AWS credentials; no AWS resources are required by the local verification commands.

### Known limitations

- Results are based on vendor snapshots with incomplete revenue disclosure and potentially revised metadata. The 365-day maturity rule does not prove historical feature availability.
- Later-label evaluation has only 23 positive releases, so its classification metrics are sensitive to individual examples.
- Load and recovery measurements apply to the documented fixture and test environment, not arbitrary production deployments.
- AWS success is owner-reported; exact live configuration, inference, teardown, and final charges are unverified.
- Model artifacts use joblib serialization and must be obtained from a trusted source.
