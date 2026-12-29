"""Check the real API over HTTP for a container started with test artifacts."""

import json
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

from tests.model_fixture import PAYLOAD


def check_container(base_url: str) -> None:
    for attempt in range(30):
        try:
            with urlopen(f"{base_url}/readyz", timeout=2) as response:
                assert json.load(response)["status"] == "healthy"
            break
        except (URLError, TimeoutError, ConnectionError):
            if attempt == 29:
                raise
            time.sleep(1)

    request = Request(
        f"{base_url}/predict",
        data=json.dumps(PAYLOAD).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=5) as response:
        prediction = json.load(response)
    assert prediction["prediction_class"] == 1
    assert prediction["model"] == "XGBoost"
    assert prediction["target_definition"] == "test fixture"


if __name__ == "__main__":
    check_container(sys.argv[1])
