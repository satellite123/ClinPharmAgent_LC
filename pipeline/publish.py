"""Шаг 4: выпуск. Вызывается только после успешной валидации."""
import json
import shutil
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient

from app.config import ROOT

MODEL = "prescription-checker"


def publish(run_dir: Path, run_id: str):
    gate = json.loads((run_dir / "gate.json").read_text("utf-8"))
    if not gate["passed"]:
        raise SystemExit("publish: gate не пройден, выпуск запрещён")
    mlflow.set_tracking_uri("sqlite:///" + (ROOT / "mlflow.db").as_posix())
    client = MlflowClient()
    version = json.loads((ROOT / "artifacts/mlflow_runs.json").read_text("utf-8"))["version"]
    try:
        prev = client.get_model_version_by_alias(MODEL, "production").version
    except Exception:
        prev = None
    client.set_registered_model_alias(MODEL, "production", str(version))
    if prev is not None and str(prev) != str(version):
        client.set_registered_model_alias(MODEL, "previous", str(prev))  # для отката
    release = {"pipeline_run": run_id, "production_version": version,
               "previous_version": prev, "gate": "passed"}
    (run_dir / "release.json").write_text(json.dumps(release, indent=2), "utf-8")
    shutil.copy(run_dir / "release.json", ROOT / "artifacts" / "release" / "current.json")
    return release
