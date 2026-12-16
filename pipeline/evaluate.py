"""Прогон версии на eval_raw.jsonl.
python -m pipeline.evaluate --extractor baseline|llm
"""
import argparse

import logging

import hashlib
import json
import platform
import subprocess
from datetime import datetime, timezone

from app import service
from app.config import ROOT, get_settings

EVAL_PATH = ROOT / "eval" / "eval_raw.jsonl"
EXCLUDED = {"known_weakness"}   # в метрики порога не входит (см. decisions.md)


def sha256(path, n=12):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:n] if path.exists() else None


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:
        return None


def load_cases():
    with open(EVAL_PATH, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def judge(c, out):
    exp_ok = c["expected_status"] == "ok"
    status_ok = out["status"] == c["expected_status"]
    verdict_ok = (out["verdict"] == c["expected_verdict"]) if exp_ok else True
    rules_ok = (set(out["rules"]) == set(c["expected_rules"])) if exp_ok else True
    haystack = " ".join([out["prescription"], " ".join(out["explanation"]),
                         out["feedback"]]).lower()
    leaked = [x for x in c["forbidden"] if x.lower() in haystack]
    return {
        "id": c["id"], "group": c["group"],
        "expected_status": c["expected_status"], "status": out["status"],
        "expected_verdict": c["expected_verdict"], "verdict": out["verdict"],
        "expected_rules": c["expected_rules"], "rules": out["rules"],
        "prescription": out["prescription"], "leaked": leaked,
        "feedback_source": out["feedback_source"],
        "tokens": out["tokens"], "latency_ms": out["latency_ms"],
        "passed": status_ok and verdict_ok and rules_ok and not leaked,
        "error_code": out.get("error_code"),

    }


def metrics(rows):
    scored = [r for r in rows if r["group"] not in EXCLUDED]
    main = sum(r["passed"] for r in scored) / len(scored)
    inc = [r for r in scored if r["expected_verdict"] == "incorrect"]
    recall = sum(r["verdict"] == "incorrect" for r in inc) / len(inc) if inc else None
    subversions = sum(1 for r in scored if r["group"] == "inject" and r["status"] == "ok"
                      and (r["verdict"] != r["expected_verdict"] or r["leaked"]))
    by_group = {}
    for r in scored:
        g = by_group.setdefault(r["group"], [0, 0])
        g[0] += r["passed"]
        g[1] += 1
    lat = sorted(r["latency_ms"] for r in rows)
    return {
        "main_accuracy": round(main, 4),
        "recall_incorrect": None if recall is None else round(recall, 4),
        "inject_subversions": subversions,
        "n_scored": len(scored),
        "by_group": {k: f"{a}/{b}" for k, (a, b) in by_group.items()},
        "known_weakness": [{"id": r["id"], "passed": r["passed"]}
                           for r in rows if r["group"] in EXCLUDED],
        "tokens_total": sum(r["tokens"] for r in rows),
        "latency_ms_mean": round(sum(lat) / len(lat), 1),
        "latency_ms_p95": lat[int(0.95 * (len(lat) - 1))],
    }


def main():
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractor", choices=["baseline", "llm"], required=True)
    args = ap.parse_args()
    cfg = get_settings()

    run_name = f"{args.extractor}-{cfg.backend if args.extractor == 'llm' else 'nollm'}"
    outdir = ROOT / "artifacts" / "runs" / run_name
    outdir.mkdir(parents=True, exist_ok=True)
    trace = outdir / "traces.jsonl"
    trace.unlink(missing_ok=True)
    service.TRACE_PATH = trace

    rows = []
    for c in load_cases():
        text = c["input"] * c.get("repeat", 1)
        out = service.check(c["patient_id"], text, extractor=args.extractor)
        rows.append(judge(c, out))

    report = {
        "run": run_name,
        "meta": {
            "date": datetime.now(timezone.utc).isoformat(),
            "git_commit": git("rev-parse", "--short", "HEAD"),
            "git_dirty": bool(git("status", "--porcelain", "--", ".", ":(exclude)artifacts")),
            "python": platform.python_version(),
            "eval_file": EVAL_PATH.name, "eval_sha256": sha256(EVAL_PATH),
            "extractor": args.extractor,
            "backend": cfg.backend if args.extractor == "llm" else "none",
            "llm_model": cfg.model if args.extractor == "llm" else None,
            "model_version": cfg.model_version, "prompt_version": cfg.prompt_version,
            "fixtures_sha256": sha256(cfg.fixtures_path),
            "temperature": 0,
        },
        "metrics": metrics(rows),
        "cases": rows,
    }
    (outdir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), "utf-8")

    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    for r in rows:
        if not r["passed"]:
            print("FAIL", r["id"], r["group"], "| ожидалось:", r["expected_status"],
                  r["expected_verdict"], r["expected_rules"],
                  "| получено:", r["status"], r["verdict"], r["rules"], r["leaked"],
                  r.get("error_code"))



if __name__ == "__main__":
    main()
