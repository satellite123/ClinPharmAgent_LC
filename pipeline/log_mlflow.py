"""Два run в MLflow (baseline, candidate), Registry, артефакты.
python -m pipeline.log_mlflow
"""
import json
import mlflow
from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient

from app.config import ROOT
from pipeline.gate import evaluate_gate

RUNS = ROOT / "artifacts" / "runs"
BASELINE_DIR = RUNS / "baseline-nollm"
CANDIDATE_DIR = RUNS / "llm-fake"       # воспроизводимая версия
REAL_DIR = RUNS / "llm-cloudru"         # реальный прогон, прикладывается как артефакт
MODEL_NAME = "prescription-checker"
EXPERIMENT = "prescription-check"


def _load(p):
    return json.loads(p.read_text("utf-8"))


def log_run(name, run_dir, baseline_report=None, extra=None):
    report = _load(run_dir / "report.json")
    meta, m = report["meta"], report["metrics"]
    ok, checks = evaluate_gate(report, baseline_report)
    gate = {"run": report["run"], "passed": ok, "checks": checks}
    (run_dir / "gate.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2), "utf-8")

    with mlflow.start_run(run_name=name) as run:
        mlflow.log_params({
            "extractor": meta["extractor"], "backend": meta["backend"],
            "llm_model": str(meta["llm_model"]), "temperature": meta["temperature"],
            "model_version": meta["model_version"], "prompt_version": meta["prompt_version"],
        })
        mlflow.set_tags({
            "git_commit": str(meta["git_commit"]), "git_dirty": str(meta["git_dirty"]),
            "eval_file": meta["eval_file"], "eval_sha256": meta["eval_sha256"],
            "fixtures_sha256": str(meta["fixtures_sha256"]), "python": meta["python"],
            "gate_passed": str(ok),
        })
        for k, v in m.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                mlflow.log_metric(k, v)
        for g, frac in m["by_group"].items():
            a, b = frac.split("/")
            mlflow.log_metric(f"group_{g}", int(a) / int(b))
        mlflow.log_artifact(str(run_dir / "report.json"), "evaluation")
        mlflow.log_artifact(str(run_dir / "gate.json"), "evaluation")
        mlflow.log_artifact(str(run_dir / "traces.jsonl"), "traces")   # трасса: request_id, версии, вердикт
        mlflow.log_artifact(str(ROOT / "eval" / "eval_raw.jsonl"), "eval")
        mlflow.log_artifact(str(ROOT / "eval" / "CHANGELOG.md"), "eval")
        mlflow.log_artifact(str(ROOT / "pipeline" / "thresholds.json"), "gate")
        if extra:
            extra(run)
        return run.info.run_id, report, ok


def main():
    mlflow.set_tracking_uri("sqlite:///" + (ROOT / "mlflow.db").as_posix())
    mlflow.set_experiment(EXPERIMENT)
    client = MlflowClient()

    base_id, base_report, _ = log_run("baseline-regex", BASELINE_DIR)

    def attach(run):
        mlflow.log_artifact(str(REAL_DIR / "report.json"), "real_cloudru_run")
        rel = ROOT / "artifacts" / "release"
        rel.mkdir(parents=True, exist_ok=True)
        # в Registry попадает манифест релиза: версии всех входных компонентов
        cand = _load(CANDIDATE_DIR / "report.json")["meta"]
        (rel / "release.json").write_text(json.dumps({
            "extractor": "llm", "llm_model": cand["llm_model"],
            "model_version": cand["model_version"], "prompt_version": cand["prompt_version"],
            "fixtures_sha256": cand["fixtures_sha256"], "eval_sha256": cand["eval_sha256"],
            "git_commit": cand["git_commit"], "run_id": run.info.run_id,
        }, ensure_ascii=False, indent=2), "utf-8")
        mlflow.log_artifacts(str(rel), "release")

    cand_id, cand_report, ok = log_run("candidate-llm", CANDIDATE_DIR, base_report, attach)

    try:
        client.create_registered_model(MODEL_NAME)
    except MlflowException:
        pass
    mv = client.create_model_version(MODEL_NAME, source=f"runs:/{cand_id}/release", run_id=cand_id)
    client.set_registered_model_alias(MODEL_NAME, "candidate", mv.version)

    summary = {"experiment": EXPERIMENT, "baseline_run_id": base_id,
               "candidate_run_id": cand_id, "registered_model": MODEL_NAME,
               "version": mv.version, "alias": "candidate", "gate_passed": ok,
               "git_commit": cand_report["meta"]["git_commit"]}
    (ROOT / "artifacts" / "mlflow_runs.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
