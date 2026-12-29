"""Extract the Helm-rendered Prometheus rules for the promtool fixture."""

import sys
from pathlib import Path

import yaml

rules = [
    resource["spec"]["groups"]
    for resource in yaml.safe_load_all(sys.stdin)
    if resource and resource.get("kind") == "PrometheusRule"
]
if len(rules) != 1:
    raise SystemExit("Expected one rendered PrometheusRule")
Path(sys.argv[1]).write_text(yaml.safe_dump({"groups": rules[0]}))
