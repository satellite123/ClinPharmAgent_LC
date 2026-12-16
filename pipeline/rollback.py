"""Откат alias production на previous.
python -m pipeline.rollback --drill   # учения: версия 2 -> откат на 1
python -m pipeline.rollback           # реальный откат
"""
import argparse
import json
from datetime import datetime, timezone

import mlflow
from mlflow.tracking import MlflowClient

from app.config import ROOT

MODEL = "prescription-checker"


def alias_version(client, alias):
    try:
        return client.get_model_version_by_alias(MODEL, alias).version
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--drill", action="store_true")
    a = ap.parse_args()
    mlflow.set_tracking_uri("sqlite:///" + (ROOT / "mlflow.db").as_posix())
    c = MlflowClient()
    log = []

    if a.drill:
        info = json.loads((ROOT / "artifacts/mlflow_runs.json").read_text("utf-8"))
        run_id = info["candidate_run_id"]
        old = alias_version(c, "production") or str(info["version"])
        mv = c.create_model_version(MODEL, source=f"runs:/{run_id}/release", run_id=run_id,
                                    tags={"note": "учебная версия для отработки отката"})
        c.set_registered_model_alias(MODEL, "previous", old)
        c.set_registered_model_alias(MODEL, "production", mv.version)
        log.append(f"выпущена учебная версия {mv.version}, previous={old}")

    prod, prev = alias_version(c, "production"), alias_version(c, "previous")
    if prev is None:
        raise SystemExit("rollback: нет alias previous, откатываться некуда")
    c.set_registered_model_alias(MODEL, "production", prev)
    c.set_registered_model_alias(MODEL, "previous", prod)   # чтобы откат можно было отменить
    log.append(f"откат: production {prod} -> {prev}")

    rec = {"ts": datetime.now(timezone.utc).isoformat(), "model": MODEL,
           "production_now": prev, "production_before": prod, "steps": log}
    (ROOT / "artifacts" / "rollback.json").write_text(
        json.dumps(rec, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(rec, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
