#!/usr/bin/env bash
set -Eeuo pipefail

artifacts=${1:?Provide an absolute results directory}
mkdir -p "$artifacts"
app_namespace=movie
monitor_namespace=monitoring
chart=deploy/helm/movie-api
app=demo-movie-api
forwards=()
cleanup() {
  for pid in "${forwards[@]}"; do kill "$pid" 2>/dev/null || true; done
  kubectl get pods,services -A -o wide > "$artifacts/final-cluster.txt" 2>&1 || true
  kubectl get events --all-namespaces --sort-by=.metadata.creationTimestamp > "$artifacts/cluster-events.txt" 2>&1 || true
  kubectl -n "$monitor_namespace" logs -l app=kube-prometheus-stack-operator --tail=80 \
    > "$artifacts/prometheus-operator.log" 2>&1 || true
}
trap cleanup EXIT

wait_for() {
  local attempt
  for attempt in $(seq 1 36); do
    if "$@"; then return; fi
    sleep 5
  done
  return 1
}

port_forward() {
  local namespace=$1 resource=$2 mapping=$3
  kubectl -n "$namespace" port-forward "$resource" "$mapping" > "$artifacts/forward-${mapping%%:*}.log" 2>&1 &
  forwards+=("$!")
}

app_rollout() { kubectl -n "$app_namespace" rollout status "deployment/$app" --timeout=180s; }
update() { helm upgrade demo "$chart" -n "$app_namespace" --reuse-values "$@"; }

kubectl create namespace "$app_namespace"
kubectl create namespace "$monitor_namespace"
helm lint "$chart"
helm template demo "$chart" > "$artifacts/rendered-api.yaml"
kubectl apply --server-side --dry-run=server -n "$app_namespace" -f "$artifacts/rendered-api.yaml" >/dev/null
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.8.1/components.yaml
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
kubectl -n kube-system rollout status deployment/metrics-server --timeout=180s
kubectl -n "$monitor_namespace" create secret generic movie-grafana-admin \
  --from-literal=admin-user=reviewer --from-literal="admin-password=$(openssl rand -hex 21)"
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm upgrade --install monitor prometheus-community/kube-prometheus-stack --version 96.11.2 \
  -n "$monitor_namespace" -f deploy/monitoring/stack-values.yaml --wait --timeout 7m
alertmanager_ready() {
  kubectl -n "$monitor_namespace" get pods -l app.kubernetes.io/name=alertmanager -o json | \
    jq -e 'any(.items[].status.conditions[]?; .type == "Ready" and .status == "True")' >/dev/null
}
wait_for alertmanager_ready
kubectl -n "$monitor_namespace" apply -f deploy/monitoring/pushgateway.yaml
python deploy/monitoring/dashboards.py --out "$artifacts/dashboard-definitions"
kubectl -n "$monitor_namespace" create configmap movie-dashboards --from-file="$artifacts/dashboard-definitions"
kubectl -n "$monitor_namespace" label configmap movie-dashboards grafana_dashboard=1

helm upgrade --install demo "$chart" -n "$app_namespace" --wait --timeout 3m \
  --set monitoring.enabled=true --set monitoring.alertDuration=15s \
  --set autoscaling.enabled=false --set replicas=1
app_rollout
kubectl -n "$app_namespace" get deployment,pods,services -o wide > "$artifacts/installed.txt"
port_forward "$app_namespace" "svc/$app" 18080:8000
wait_for curl -fsS http://127.0.0.1:18080/readyz > "$artifacts/ready.json"
uv run --locked python -m tests.smoke_container http://127.0.0.1:18080

kubectl -n "$app_namespace" run movie-load --image=locustio/locust:2.49.0 --restart=Never \
  --command -- /bin/sh -c 'sleep 3600'
kubectl -n "$app_namespace" wait --for=condition=Ready pod/movie-load --timeout=120s
kubectl -n "$app_namespace" exec -i movie-load -- sh -c 'cat >/tmp/locustfile.py' < experiments/locustfile.py
load() {
  local name=$1 duration=$2 uses=$3
  kubectl -n "$app_namespace" exec movie-load -- locust -f /tmp/locustfile.py --headless \
    --host "http://$app:8000" --users "$uses" --spawn-rate 8 --run-time "$duration" \
    --exit-code-on-error 0 --csv "/tmp/$name" > "$artifacts/$name.log" 2>&1
  for filename in stats stats_history failures; do
    kubectl -n "$app_namespace" exec movie-load -- cat "/tmp/${name}_${filename}.csv" > "$artifacts/${name}_${filename}.csv"
  done
}
load one-replica 35s 20
kubectl -n "$app_namespace" top pods > "$artifacts/one-replica-resources.txt"
update --set replicas=3
app_rollout
load three-replicas 35s 20
kubectl -n "$app_namespace" top pods > "$artifacts/three-replica-resources.txt"

before=$(kubectl -n "$app_namespace" get pods -l app.kubernetes.io/name=movie-api -o name | head -n 1)
printf '%s\n' "$before" > "$artifacts/deleted-pod.txt"
/usr/bin/time -f 'replacement_seconds=%e' -o "$artifacts/self-healing.time" bash -ec '
  kubectl -n movie delete "$1" --wait=false
  kubectl -n movie wait --for=delete "$1" --timeout=60s
  kubectl -n movie rollout status deployment/demo-movie-api --timeout=90s
' bash "$before"
kubectl -n "$app_namespace" get pods -o wide > "$artifacts/replaced-pods.txt"

update --set autoscaling.enabled=true --set autoscaling.minReplicas=1 --set autoscaling.maxReplicas=4 \
  --set autoscaling.targetCPUUtilization=40
app_rollout
kubectl -n "$app_namespace" get deployment "$app" -o json | jq -e '.spec.replicas == 1' > "$artifacts/autoscaling-baseline.json"
load autoscaler 115s 45 &
load_pid=$!
for _ in $(seq 1 12); do
  kubectl -n "$app_namespace" get hpa -o json | jq -c '.items[0].status' >> "$artifacts/autoscaling.jsonl"
  kubectl -n "$app_namespace" top pods >> "$artifacts/autoscaler-resources.txt" || true
  sleep 10
done
wait "$load_pid"
jq -e -s 'any(.[]; (.desiredReplicas // 0) > 1 and (.currentReplicas // 0) > 1)' "$artifacts/autoscaling.jsonl" >/dev/null

prom_service=$(kubectl -n "$monitor_namespace" get svc -l app=kube-prometheus-stack-prometheus -o jsonpath='{.items[0].metadata.name}')
alert_service=$(kubectl -n "$monitor_namespace" get svc -l app=kube-prometheus-stack-alertmanager -o jsonpath='{.items[0].metadata.name}')
graf_service=$(kubectl -n "$monitor_namespace" get svc -l app.kubernetes.io/name=grafana -o jsonpath='{.items[0].metadata.name}')
port_forward "$monitor_namespace" "svc/$prom_service" 19090:9090
port_forward "$monitor_namespace" "svc/$alert_service" 19093:9093
port_forward "$monitor_namespace" "svc/$graf_service" 13000:80
port_forward "$monitor_namespace" svc/movie-pushgateway 19091:9091
wait_for curl -fsS http://127.0.0.1:19090/-/ready >/dev/null
wait_for curl -fsS http://127.0.0.1:19091/-/ready >/dev/null
prom_metric() {
  curl -fsSG http://127.0.0.1:19090/api/v1/query --data-urlencode "query=$1" | jq -e 'select(.status=="success" and (.data.result|length)>0)'
}
wait_for prom_metric 'movie_model_info' > "$artifacts/prometheus-model.json"
wait_for prom_metric 'movie_http_requests_total{route="/predict"}' > "$artifacts/prometheus-api.json"
python - "$artifacts" <<'PY'
import csv, sys
from pathlib import Path
w=Path(sys.argv[1])
for file in ('monitor-reference.csv','monitor-current.csv'):
    with (w/file).open('w',newline='') as f:
        out=csv.writer(f); out.writerow(('budget','runtime','release_date'))
        out.writerows((500_000+i*3000,70+i%100,'2020-01-01') for i in range(240))
PY
uv --directory deploy/monitoring run --locked python drift.py \
  --reference "$artifacts/monitor-reference.csv" --current "$artifacts/monitor-current.csv" \
  --simulate-shift --out "$artifacts/evidently" --pushgateway http://127.0.0.1:19091 \
  --evaluation "$PWD/docs/evidence/evaluation.json"
wait_for prom_metric movie_model_quality_score > "$artifacts/prometheus-labelled-quality.json"
alert() {
  curl -fsS http://127.0.0.1:19093/api/v2/alerts | jq -e --arg alert "$1" '[.[] | select(.labels.alertname == $alert and .status.state == "active")] | select(length>0)'
}
wait_for alert MovieFeatureDrift > "$artifacts/alertmanager-drift.json"
graf_password=$(kubectl -n "$monitor_namespace" get secret movie-grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d)
verify_grafana() {
  curl -fsS -u "reviewer:$graf_password" 'http://127.0.0.1:13000/api/search?tag=movie-revenue' | jq -e 'select(length==4)'
}
wait_for verify_grafana > "$artifacts/grafana-provisioned-dashboards.json"
grafana_samples() {
  curl -fsSG -u "reviewer:$graf_password" 'http://127.0.0.1:13000/api/datasources/proxy/uid/prometheus/api/v1/query' \
    --data-urlencode "query=$1" | jq -e 'select(.status=="success" and (.data.result|length)>0)'
}
for metric in movie_model_info movie_model_quality_score kube_deployment_spec_replicas movie_http_requests_total; do
  wait_for grafana_samples "$metric" > "$artifacts/grafana-$metric.json"
done
unset graf_password

update --set autoscaling.enabled=false --set replicas=2 --set model.image=movie-model:updated \
  --set-string model.version=fixture-2 --set-string model.manifestSha256="${MOVIE_UPDATED_MANIFEST_SHA256:?Missing updated fixture manifest checksum}"
app_rollout
port_forward "$app_namespace" "svc/$app" 18082:8000
wait_for curl -fsS http://127.0.0.1:18082/readyz | jq -e 'select(.model_version=="fixture-2")' > "$artifacts/updated-release.json"
healthy_revision=$(helm history demo -n "$app_namespace" -o json | jq -r '.[-1].revision')
update --set-string model.version=invalid --set-string rollout.maxUnavailable='100%'
wait_for kubectl -n "$app_namespace" get pods -l app.kubernetes.io/name=movie-api --field-selector status.phase=Running -o name
if kubectl -n "$app_namespace" rollout status "deployment/$app" --timeout=35s > "$artifacts/faulty-rollout.txt" 2>&1; then
  echo 'The intentionally invalid version unexpectedly rolled out' >&2
  exit 1
fi
kubectl -n "$app_namespace" get pods -o wide > "$artifacts/faulty-pods.txt"
wait_for alert MovieReplicasUnavailable > "$artifacts/alertmanager-unavailable.json"
/usr/bin/time -f 'rollback_seconds=%e' -o "$artifacts/rollback.time" \
  helm rollback demo "$healthy_revision" -n "$app_namespace" --wait --timeout 3m
app_rollout
port_forward "$app_namespace" "svc/$app" 18081:8000
wait_for curl -fsS http://127.0.0.1:18081/readyz > "$artifacts/rollback-ready.json"
jq -e '.model_version == "fixture-2"' "$artifacts/rollback-ready.json" >/dev/null
helm uninstall demo -n "$app_namespace" --wait --timeout 2m
# Let the monitoring operator finalize the custom resources before Helm removes it.
kubectl -n "$monitor_namespace" delete "prometheus/$prom_service" "alertmanager/$alert_service" \
  --wait --timeout=90s
helm uninstall monitor -n "$monitor_namespace" --wait --timeout 3m
helm list -A -o json > "$artifacts/helm-cleanup.json"
jq -e 'length == 0' "$artifacts/helm-cleanup.json" >/dev/null
