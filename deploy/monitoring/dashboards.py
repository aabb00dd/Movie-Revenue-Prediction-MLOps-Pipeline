"""Generate and provision four Grafana dashboards with predictable UIDs."""

import argparse
import json
from pathlib import Path

DASHBOARDS = {
    "movie-api": (
        "Movie API performance",
        [
            (
                "Prediction requests per second",
                'sum(rate(movie_http_requests_total{route=~"/predict.*"}[2m]))',
            ),
            (
                "P50, P95 and P99 latency (seconds)",
                [
                    (
                        f"P{round(quantile * 100)}",
                        f'histogram_quantile({quantile}, sum by (le) (rate(movie_http_request_duration_seconds_bucket{{route=~"/predict.*"}}[2m])))',
                    )
                    for quantile in (0.50, 0.95, 0.99)
                ],
            ),
            (
                "HTTP error ratio",
                'sum(rate(movie_http_requests_total{status=~"[45]..",route=~"/predict.*"}[2m])) / clamp_min(sum(rate(movie_http_requests_total{route=~"/predict.*"}[2m])),0.001)',
            ),
            ("Active requests", "sum(movie_http_active_requests)"),
            (
                "Successful predictions per second",
                "sum by (version, class) (rate(movie_predictions_total[2m]))",
            ),
        ],
    ),
    "movie-kube": (
        "Movie Kubernetes infrastructure",
        [
            (
                "Running API pods",
                'sum(kube_pod_status_phase{pod=~".*-movie-api-.*",phase="Running"} == 1)',
            ),
            (
                "CPU cores by API pod",
                'sum by(pod) (rate(container_cpu_usage_seconds_total{pod=~".*-movie-api-.*",container="api"}[2m]))',
            ),
            (
                "Working set bytes by API pod",
                'sum by(pod) (container_memory_working_set_bytes{pod=~".*-movie-api-.*",container="api"})',
            ),
            (
                "Container restarts",
                'sum by(pod) (kube_pod_container_status_restarts_total{pod=~".*-movie-api-.*",container="api"})',
            ),
            (
                "Deployment replicas",
                [
                    (
                        "Requested",
                        'kube_deployment_spec_replicas{deployment=~".*-movie-api"}',
                    ),
                    (
                        "Available",
                        'kube_deployment_status_replicas_available{deployment=~".*-movie-api"}',
                    ),
                ],
            ),
            (
                "Horizontal autoscaler",
                [
                    (
                        "Current",
                        'kube_horizontalpodautoscaler_status_current_replicas{horizontalpodautoscaler=~".*-movie-api"}',
                    ),
                    (
                        "Desired",
                        'kube_horizontalpodautoscaler_status_desired_replicas{horizontalpodautoscaler=~".*-movie-api"}',
                    ),
                ],
            ),
        ],
    ),
    "movie-ml": (
        "Movie model and input monitoring",
        [
            (
                "Prediction class rates",
                "sum by (class, version) (rate(movie_predictions_total[2m]))",
            ),
            (
                "Prediction probability buckets (observations/sec)",
                "sum by (le) (rate(movie_high_revenue_probability_bucket[2m]))",
            ),
            (
                "Budget buckets in USD (observations/sec)",
                "sum by (le) (rate(movie_request_budget_usd_bucket[2m]))",
            ),
            (
                "Runtime buckets in minutes (observations/sec)",
                "sum by (le) (rate(movie_request_runtime_minutes_bucket[2m]))",
            ),
            (
                "Missing optional inputs per second",
                [("{{field}}", "sum by (field) (rate(movie_missing_input_total[2m]))")],
            ),
            (
                "Detected feature drift",
                [("{{feature}}", "movie_feature_drift_detected")],
            ),
            ("Active model release", "max by (version) (movie_model_info)"),
        ],
    ),
    "movie-quality": (
        "Movie labelled model quality",
        [
            (
                "ROC-AUC by model and label cohort",
                'movie_model_quality_score{metric="roc_auc"}',
            ),
            ("F1 by model and label cohort", 'movie_model_quality_score{metric="f1"}'),
            (
                "Precision and recall",
                'movie_model_quality_score{metric=~"precision|recall"}',
            ),
            ("Labelled observations", "movie_model_quality_labelled_rows"),
        ],
    ),
}


def dashboard(uid, name, charts):
    panels = []
    for index, (title, queries) in enumerate(charts):
        targets = (
            [
                (
                    "{{pod}} {{version}} {{class}} {{le}} {{metric}} {{model}} {{scope}}",
                    queries,
                )
            ]
            if isinstance(queries, str)
            else queries
        )
        panels.append(
            {
                "id": index + 1,
                "title": title,
                "type": "timeseries",
                "gridPos": {
                    "h": 8,
                    "w": 12,
                    "x": 12 * (index % 2),
                    "y": 8 * (index // 2),
                },
                "datasource": {"type": "prometheus", "uid": "prometheus"},
                "targets": [
                    {"refId": chr(65 + j), "expr": expression, "legendFormat": legend}
                    for j, (legend, expression) in enumerate(targets)
                ],
            }
        )
    return {
        "uid": uid,
        "title": name,
        "editable": False,
        "refresh": "30s",
        "schemaVersion": 39,
        "time": {"from": "now-30m", "to": "now"},
        "panels": panels,
        "tags": ["movie-revenue"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    for uid, (name, charts) in DASHBOARDS.items():
        (args.out / f"{uid}.json").write_text(
            json.dumps(dashboard(uid, name, charts), indent=2) + "\n"
        )


if __name__ == "__main__":
    main()
