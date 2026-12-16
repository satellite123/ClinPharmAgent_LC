"""Одна команда: prepare -> evaluate -> validate -> publish.
python -m pipeline.run_all --extractor llm|baseline
"""
import argparse
import subprocess
import sys
import uuid
from datetime import datetime, timezone

from app.config import ROOT
from pipeline.prepare import prepare
from pipeline.publish import publish
from pipeline.validate import validate

BASELINE = ROOT / "artifacts/runs/baseline-nollm/report.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractor", choices=["llm", "baseline"], default="llm")
    a = ap.parse_args()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-") + uuid.uuid4().hex[:4]
    run_dir = ROOT / "artifacts" / "pipeline_runs" / run_id
    print("run:", run_id)

    prepare(run_dir)
    print("prepare: ok")
    subprocess.run([sys.executable, "-m", "pipeline.evaluate", "--extractor", a.extractor],
                   cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    name = "baseline-nollm" if a.extractor == "baseline" else "llm-fake"
    report = ROOT / "artifacts/runs" / name / "report.json"
    print("evaluate: ok")

    ok, checks = validate(report, BASELINE, run_dir)
    for c in checks:
        print("  ", "PASS" if c["ok"] else "FAIL", c["check"], c["got"])
    if not ok:
        print("validate: BLOCKED, publish не выполнен")
        sys.exit(1)
    print("validate: ok")
    print("publish:", publish(run_dir, run_id))


if __name__ == "__main__":
    main()
