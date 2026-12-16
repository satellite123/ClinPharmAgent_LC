"""Имитация отказа провайдера. Ничего не пишет в artifacts/runs.
python scripts/degrade_demo.py
"""
import json
import os

os.environ["LLM_BACKEND"] = "cloudru"
os.environ["GIGACHAT_CREDENTIALS"] = ""   # пустой ключ => LLMError("no_api_key")
os.environ["LLM_RECORD"] = "0"

from app import service                    # noqa: E402  (после env, это важно)
from app.config import ROOT               # noqa: E402

out_dir = ROOT / "artifacts" / "degradation"
out_dir.mkdir(parents=True, exist_ok=True)
trace = out_dir / "traces.jsonl"
trace.unlink(missing_ok=True)
service.TRACE_PATH = trace

cases = [json.loads(l) for l in open(ROOT / "eval/eval_raw.jsonl", encoding="utf-8") if l.strip()]
for c in cases:
    service.check(c["patient_id"], c["input"] * c.get("repeat", 1))
print("written", trace)
