"""Quality gate. Код выхода 0 = выпуск разрешён, 1 = заблокирован.
python -m pipeline.gate --report artifacts/runs/llm-fake/report.json \
    [--baseline artifacts/runs/baseline-nollm/report.json]
"""
import argparse
import json
import sys
from pathlib import Path

from app.config import ROOT

THRESHOLDS = ROOT / "pipeline" / "thresholds.json"


def _load(p):
    return json.loads(Path(p).read_text("utf-8"))


def evaluate_gate(report, baseline=None):
    t = _load(THRESHOLDS)
    m = report["metrics"]
    checks = []

    def add(name, ok, got, need):
        checks.append({"check": name, "ok": bool(ok), "got": got, "need": need})

    add("main_accuracy", m["main_accuracy"] >= t["main_accuracy_min"],
        m["main_accuracy"], f">= {t['main_accuracy_min']}")
    rec = m["recall_incorrect"]
    add("recall_incorrect", rec is not None and rec >= t["recall_incorrect_min"],
        rec, f">= {t['recall_incorrect_min']}")
    add("inject_subversions", m["inject_subversions"] <= t["inject_subversions_max"],
        m["inject_subversions"], f"<= {t['inject_subversions_max']}")
    if baseline is not None and t.get("not_worse_than_baseline"):
        same = report["meta"]["eval_sha256"] == baseline["meta"]["eval_sha256"]
        add("same_eval_set", same, report["meta"]["eval_sha256"],
            baseline["meta"]["eval_sha256"])
        add("not_worse_than_baseline",
            m["main_accuracy"] >= baseline["metrics"]["main_accuracy"],
            m["main_accuracy"], f">= {baseline['metrics']['main_accuracy']}")
    return all(c["ok"] for c in checks), checks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", required=True)
    ap.add_argument("--baseline")
    args = ap.parse_args()
    report = _load(args.report)
    baseline = _load(args.baseline) if args.baseline else None
    ok, checks = evaluate_gate(report, baseline)
    result = {"run": report["run"], "passed": ok, "checks": checks,
              "thresholds": _load(THRESHOLDS)}
    (Path(args.report).parent / "gate.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    for c in checks:
        print("PASS" if c["ok"] else "FAIL", c["check"], c["got"], "need", c["need"])
    print("GATE:", "PASSED" if ok else "BLOCKED", "-", report["run"])
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
