"""Шаг 1: проверка входов и манифест. Падает, если чего-то нет."""
import hashlib
import json
from pathlib import Path

from app.config import ROOT, get_settings

INPUTS = ["eval/eval_raw.jsonl", "rules/rules.json", "rules/class_mapping.json",
          "rules/patients.json", "pipeline/thresholds.json"]


def sha(p):
    return hashlib.sha256((ROOT / p).read_bytes()).hexdigest()[:12]


def prepare(run_dir: Path):
    missing = [p for p in INPUTS if not (ROOT / p).exists()]
    if missing:
        raise SystemExit(f"prepare: нет файлов {missing}")
    cfg = get_settings()
    if cfg.backend == "fake" and not cfg.fixtures_path.exists():
        raise SystemExit("prepare: backend=fake, но нет eval/fixtures/llm_responses.json")
    n = sum(1 for l in open(ROOT / "eval/eval_raw.jsonl", encoding="utf-8") if l.strip())
    manifest = {"inputs": {p: sha(p) for p in INPUTS}, "eval_cases": n,
                "fixtures_sha256": sha("eval/fixtures/llm_responses.json")
                if cfg.fixtures_path.exists() else None,
                "backend": cfg.backend, "prompt_version": cfg.prompt_version}
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "prepare.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8")
    return manifest
