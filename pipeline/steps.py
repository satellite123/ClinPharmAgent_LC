"""Шаги pipeline для Airflow: python -m pipeline.steps prepare|validate|publish <run_id> [extractor]"""
import re
import sys

from app.config import ROOT, get_settings
from pipeline.prepare import prepare
from pipeline.publish import publish
from pipeline.validate import validate

BASELINE = ROOT / "artifacts/runs/baseline-nollm/report.json"


def run_dir(run_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", run_id)   # run_id Airflow содержит ':' и '+'
    return ROOT / "artifacts" / "pipeline_runs" / safe


def report_path(extractor):
    name = "baseline-nollm" if extractor == "baseline" else f"llm-{get_settings().backend}"
    return ROOT / "artifacts/runs" / name / "report.json"


def main():
    cmd, run_id = sys.argv[1], sys.argv[2]
    d = run_dir(run_id)
    d.mkdir(parents=True, exist_ok=True)
    if cmd == "prepare":
        prepare(d)
        print("prepare: ok")
    elif cmd == "validate":
        ok, checks = validate(report_path(sys.argv[3]), BASELINE, d)
        for c in checks:
            print("PASS" if c["ok"] else "FAIL", c["check"], c["got"])
        if not ok:
            print("validate: BLOCKED")
            sys.exit(1)
        print("validate: ok")
    elif cmd == "publish":
        print("publish:", publish(d, run_id))
    else:
        sys.exit(f"unknown command {cmd}")


if __name__ == "__main__":
    main()
