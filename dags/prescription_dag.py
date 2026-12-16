from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG   # если ImportError: from airflow import DAG

PROJECT = "/Users/kseniasorokina/projects/ClinPharmAgent_LC"           # поправьте путь
PY = "/Users/kseniasorokina/projects/ClinPharmAgent_LC/my_venv/bin/python"                              # which python в my_venv


def cmd(module, *args):
    return f"cd {PROJECT} && {PY} -m {module} {' '.join(args)}"


with DAG(
    "prescription_check",
    start_date=datetime(2026, 12, 1),
    schedule=None,                      # ручной запуск
    catchup=False,
    params={"extractor": "llm"},
    default_args={"retries": 1, "retry_delay": timedelta(seconds=10)},
) as dag:
    prepare = BashOperator(
        task_id="prepare",
        bash_command=cmd("pipeline.steps", "prepare", "{{ run_id }}"))
    evaluate = BashOperator(
        task_id="evaluate", retries=0,
        bash_command=cmd("pipeline.evaluate", "--extractor", "{{ params.extractor }}"))
    validate = BashOperator(
        task_id="validate", retries=0,    # блокировка gate не лечится повтором
        bash_command=cmd("pipeline.steps", "validate", "{{ run_id }}", "{{ params.extractor }}"))
    publish = BashOperator(
        task_id="publish",
        bash_command=cmd("pipeline.steps", "publish", "{{ run_id }}"))

    prepare >> evaluate >> validate >> publish

