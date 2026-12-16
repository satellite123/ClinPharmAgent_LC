"""Шаг 3: quality gate. Возвращает False при блокировке."""
import json
from pathlib import Path

from pipeline.gate import evaluate_gate


def validate(report_path: Path, baseline_path: Path, run_dir: Path):
    report = json.loads(report_path.read_text("utf-8"))
    baseline = json.loads(baseline_path.read_text("utf-8"))
    ok, checks = evaluate_gate(report, baseline)
    (run_dir / "gate.json").write_text(json.dumps(
        {"run": report["run"], "passed": ok, "checks": checks},
        ensure_ascii=False, indent=2), "utf-8")
    return ok, checks
