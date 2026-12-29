"""Promote validated model versions, roll back and export immutable releases."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import mlflow
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from src.config import MLFLOW_TRACKING_URI
from src.predict import BUNDLE_FILES, digest


def current_version(client: MlflowClient, name: str) -> str | None:
    try:
        return str(client.get_model_version_by_alias(name, "champion").version)
    except MlflowException as error:
        if error.error_code == "RESOURCE_DOES_NOT_EXIST" or (
            error.error_code == "INVALID_PARAMETER_VALUE"
            and "alias" in str(error).lower()
        ):
            return None
        raise


def promote(
    client: MlflowClient, name: str, version: str, *, rollback: bool = False
) -> dict:
    model = client.get_model_version(name, version)
    if model.status != "READY" or model.tags.get("quality_gate_passed") != "true":
        raise ValueError("This candidate did not pass the recorded quality gate")
    with TemporaryDirectory() as temp:
        evaluation = Path(
            client.download_artifacts(
                model.run_id, "evaluation/model_metadata.json", temp
            )
        )
        receipt = json.loads(evaluation.read_text())
    checks = receipt.get("quality_checks", {})
    if (
        receipt.get("model_version") != str(model.version)
        or receipt.get("run_id") != model.run_id
        or receipt.get("quality_gate_passed") is not True
        or not checks
        or not all(value is True for value in checks.values())
    ):
        raise ValueError(
            "No passing evaluation receipt was found for this model version"
        )
    if rollback and model.tags.get("ever_promoted") != "true":
        raise ValueError("Rollback requires a previously promoted version")
    previous = current_version(client, name)
    if previous != version:
        if (
            not rollback
            and previous is not None
            and receipt.get("incumbent", {}).get("version") != previous
        ):
            raise ValueError(
                "Compare the candidate with the current champion before promoting it"
            )
        if previous is not None:
            client.set_registered_model_alias(name, "previous", previous)
        client.set_registered_model_alias(name, "champion", version)
    client.set_model_version_tag(name, version, "ever_promoted", "true")
    return {
        "name": name,
        "champion": version,
        "previous": previous,
        "rollback": rollback,
    }


def export(client: MlflowClient, name: str, selector: str, output: Path) -> dict:
    registered = (
        client.get_model_version(name, selector)
        if selector.isdecimal()
        else client.get_model_version_by_alias(name, selector)
    )
    if registered.status != "READY":
        raise ValueError("Model registry version is not ready")
    version = str(registered.version)
    if output.exists():
        raise FileExistsError("Choose a new release output directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp:
        directory = Path(temp)
        download = directory / "download"
        download.mkdir()
        model = Path(
            mlflow.artifacts.download_artifacts(
                artifact_uri=f"models:/{name}/{registered.version}",
                dst_path=str(download),
            )
        )
        evaluation = Path(
            client.download_artifacts(
                registered.run_id, "evaluation/model_metadata.json", str(download)
            )
        )
        metadata = json.loads(evaluation.read_text())
        if (
            metadata["run_id"] != registered.run_id
            or metadata["model_version"] != version
        ):
            raise ValueError("The registry entry does not match the evaluation receipt")
        stage = directory / "release"
        stage.mkdir()
        for filename in sorted(BUNDLE_FILES - {"model_metadata.json"}):
            shutil.copyfile(model / "extra_files" / filename, stage / filename)
        (stage / "model_metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n"
        )
        hashes = {
            filename: digest(stage / filename) for filename in sorted(BUNDLE_FILES)
        }
        (stage / "release_manifest.json").write_text(
            json.dumps(
                {
                    "name": name,
                    "version": version,
                    "files": hashes,
                },
                indent=2,
            )
            + "\n"
        )
        stage.rename(output)
    return {
        "name": name,
        "version": version,
        "manifest_sha256": digest(output / "release_manifest.json"),
        "quality_gate_passed": metadata["quality_gate_passed"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", default="movie-revenue")
    commands = parser.add_subparsers(dest="action", required=True)
    for command in ("promote", "rollback"):
        commands.add_parser(command).add_argument("version")
    exporter = commands.add_parser("export")
    exporter.add_argument(
        "version", help="Immutable version number or a registry alias"
    )
    exporter.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
    client = MlflowClient()
    if args.action == "export":
        result = export(client, args.name, args.version, args.out)
    else:
        result = promote(
            client, args.name, args.version, rollback=args.action == "rollback"
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
