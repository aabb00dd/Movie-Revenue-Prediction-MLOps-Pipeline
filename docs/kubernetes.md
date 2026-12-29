# Kubernetes deployment and reliability experiments

The API uses a Kubernetes Deployment, ClusterIP Service and dedicated read-only model volume. An init container stages the release from a local bundle image or private S3. Application and init processes run as UID 10001, drop all capabilities, and receive no Kubernetes API token. The readiness check loads and validates the expected model. CPU and memory requests/limits are part of the chart. The horizontal autoscaler uses CPU utilization and requires Metrics Server.

## Local deployment with kind

Use Docker, kind, kubectl and Helm 3. Create an exported registry release as described in the [reproduction guide](model-evaluation.md#reproduce-training-and-deploy-a-release).

```sh
kind create cluster --name movie --wait 120s
kubectl create namespace movie
docker build -t movie-api:local .
docker build -f deploy/model-bundle.Dockerfile -t movie-model:local models/release-1
kind load docker-image --name movie movie-api:local movie-model:local
helm lint deploy/helm/movie-api
helm upgrade --install demo deploy/helm/movie-api -n movie \
  --set autoscaling.enabled=false --set replicas=2 \
  --set-string model.version=1 \
  --set-string model.manifestSha256="$MOVIE_MANIFEST_SHA256" --wait
kubectl -n movie port-forward svc/demo-movie-api 18080:8000
```

With the cluster dedicated to local testing, install Metrics Server and allow it to use the kind kubelet's local certificate. Use properly issued serving certificates for shared clusters.

```sh
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.8.1/components.yaml
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
kubectl -n kube-system rollout status deployment/metrics-server
helm upgrade demo deploy/helm/movie-api -n movie --reuse-values --set autoscaling.enabled=true
kubectl -n movie get hpa -w
```

Standard kind networking may lack NetworkPolicy enforcement. The chart keeps endpoints internal and defines an ingress policy for implementations that enforce it. For shared clusters, authenticate access at the gateway and configure TLS and rate limiting according to the environment.

## Experiments

The [hosted kind workflow](../.github/workflows/platform.yml) builds an API image and a small training-fixture image. Its [experiment runner](../.github/scripts/kind-verify.sh) installs the charts, runs in-cluster Locust traffic through the Service, samples Metrics Server and autoscaler status, deletes a pod, attempts a rollout with an invalid model version, rolls back, and removes both Helm releases. The fixture establishes infrastructure behavior. The [native API receipt](evidence/api.json) verifies the genuine registered model separately.

The completed hosted run used the same 20-user, 35-second workload for each fixed-replica run. The later HPA run used 45 users for 115 seconds.

| Hosted kind run | Requests | Failures | Requests/sec | P50 | P95 | P99 |
|---|---:|---:|---:|---:|---:|---:|
| One replica | 6,002 | 0 | 171.8 | 99 ms | 150 ms | 170 ms |
| Three replicas | 11,889 | 0 | 339.4 | 41 ms | 72 ms | 92 ms |
| HPA workload | 18,603 | 0 | 161.8 | 250 ms | 350 ms | 430 ms |

Kubernetes replaced a deleted pod in 6.44 seconds. Metrics Server and the autoscaler recorded the transition from one replica to four. Helm restored `fixture-2` in 13.03 seconds after the invalid release failed readiness. Both releases uninstalled and the disposable cluster was removed. CPU and memory samples are in the [measurement receipt](evidence/kind-final.json). [Cleanup log](evidence/kind-cleanup-log.txt)

- The one- and three-replica intervals use the same workload, concurrency and duration. Record aggregate and per-route throughput, error count and P50/P95/P99 from the Locust CSV, and resource samples from Kubernetes.
- The autoscaling interval uses higher load. Check both desired and current replica counts in the saved timeline. Local virtual-machine contention, HTTP connection reuse and CPU target settings affect measured scaling.
- For a model update, create a new bundle image, load its tag into kind, and update the bundle image, numeric version and manifest SHA together. For recovery, `helm history` shows the previous revision and `helm rollback demo <revision> -n movie --wait` restores it. Registry alias rollback and Kubernetes rollout are separate operations.
- The workflow uses a deliberately invalid model setting in a disposable cluster. It lowers availability to exercise an alert and then verifies a healthy rollback. Use the default rolling policy in normal deployments.

```sh
helm uninstall demo -n movie --wait
kind delete cluster --name movie
```
