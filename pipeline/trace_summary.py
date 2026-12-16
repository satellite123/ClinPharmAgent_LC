"""Сводка по трассам и проверка порогов тревоги.
python -m pipeline.trace_summary artifacts/runs/llm-fake/traces.jsonl
Код выхода 2 = тревога.
"""
import json
import sys
from collections import Counter
from pathlib import Path

ERROR_STATUSES = {"provider_error", "internal_error"}
ALERTS = {"error_rate_max": 0.05, "p95_ms_max": 10000, "not_recognized_rate_max": 0.30}


def summarize(path):
    rows = [json.loads(l) for l in Path(path).read_text("utf-8").splitlines() if l.strip()]
    n = len(rows)
    lat = sorted(r["latency_ms"] for r in rows)
    st = Counter(r["status"] for r in rows)
    s = {
        "requests": n,
        "by_status": dict(st),
        "error_rate": round(sum(st[k] for k in ERROR_STATUSES) / n, 4),
        "not_recognized_rate": round(st["not_recognized"] / n, 4),
        "latency_ms_mean": round(sum(lat) / n, 1),
        "latency_ms_p95": lat[int(0.95 * (n - 1))],
        "tokens_total": sum(r["tokens"] for r in rows),
        "by_version": dict(Counter(f"{r['model_version']}/{r['prompt_version']}" for r in rows)),
        "by_feedback_source": dict(Counter(str(r["feedback_source"]) for r in rows)),
    }
    alerts = []
    if s["error_rate"] > ALERTS["error_rate_max"]:
        alerts.append(f"error_rate {s['error_rate']} > {ALERTS['error_rate_max']}")
    if s["latency_ms_p95"] > ALERTS["p95_ms_max"]:
        alerts.append(f"p95 {s['latency_ms_p95']} ms > {ALERTS['p95_ms_max']}")
    if s["not_recognized_rate"] > ALERTS["not_recognized_rate_max"]:
        alerts.append(f"not_recognized_rate {s['not_recognized_rate']} > {ALERTS['not_recognized_rate_max']}")
    return s, alerts


if __name__ == "__main__":
    summary, alerts = summarize(sys.argv[1])
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("ALERTS:", alerts or "none")
    sys.exit(2 if alerts else 0)
