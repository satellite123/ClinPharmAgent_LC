import json

from app.config import ROOT
from pipeline.gate import evaluate_gate


def _load(name):
    return json.loads((ROOT / "artifacts/runs" / name / "report.json").read_text("utf-8"))


def test_gate_passes_candidate():
    ok, _ = evaluate_gate(_load("llm-fake"), _load("baseline-nollm"))
    assert ok


def test_gate_blocks_baseline():
    ok, checks = evaluate_gate(_load("baseline-nollm"))
    assert not ok
    assert any(c["check"] == "inject_subversions" and not c["ok"] for c in checks)


def test_gate_blocks_degraded_report():
    rep = _load("llm-fake")
    rep["metrics"]["main_accuracy"] = 0.5
    ok, _ = evaluate_gate(rep)
    assert not ok
