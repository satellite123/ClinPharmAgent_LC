# Проверка назначений студентов (ClinPharmAgent)

Учебная система: студент пишет назначение лечения свободным текстом, система
извлекает препарат, дозу и контроль, детерминированный движок правил выносит
вердикт (correct/warning/incorrect), модель пишет отзыв.
Не медицинский совет. Пациенты синтетические.

Путь выполнения по заданию: Б (внешний endpoint cloud.ru, GigaChat3-10B-A1.8B).
Тесты, CI и воспроизведение работают на FakeAdapter без сети и ключа.

## Архитектура
текст -> экстрактор (baseline: regex / candidate: LLM + фильтр инъекций)
      -> rules_engine (вердикт) -> журнал -> отзыв (LLM или текст правила) -> трасса

app/ сервис, адаптер LLM, экстракторы, движок | rules/ база правил и пациенты
eval/ набор e1, рубрика, changelog, фикстуры | pipeline/ шаги и gate
dags/ DAG Airflow | artifacts/ отчёты, трассы, логи запусков, скриншоты | docs/ решения и разбор ошибок

## Требования
Python 3.13 (основная среда). Airflow ставится в отдельную среду. Ключ нужен только
для записи новых фикстур. Для проверки хватит ноутбука без GPU.

## Установка
python -m venv my_venv && source my_venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # LLM_BACKEND=fake, LLM_RECORD=0, ключ не нужен

## Оценка качества (без сети)
python -m pipeline.evaluate --extractor baseline
python -m pipeline.evaluate --extractor llm
python -m pipeline.gate --report artifacts/runs/llm-fake/report.json \
       --baseline artifacts/runs/baseline-nollm/report.json   # exit 0 = допущен
python -m pipeline.gate --report artifacts/runs/baseline-nollm/report.json  # exit 1 = заблокирован

## MLflow
python -m pipeline.log_mlflow
mlflow ui --backend-store-uri sqlite:///mlflow.db   # http://127.0.0.1:5000
Run ID и версия Registry: artifacts/mlflow_runs.json

## Pipeline (prepare -> evaluate -> validate -> publish)
python -m pipeline.run_all --extractor llm        # выпуск
python -m pipeline.run_all --extractor baseline   # validate блокирует, publish не выполняется
Каждый запуск пишет в свою папку artifacts/pipeline_runs/<run_id>, повтор не портит результаты.

## Airflow (отдельная среда, Python-версия по установке)
python -m venv ~/airflow_venv && source ~/airflow_venv/bin/activate && pip install apache-airflow
export AIRFLOW__CORE__DAGS_FOLDER=$PWD/dags AIRFLOW__CORE__LOAD_EXAMPLES=False
airflow db migrate && airflow dags reserialize
airflow dags test prescription_check                                   # успех
airflow dags test prescription_check --conf '{"extractor": "baseline"}'  # validate блокирует
Перед запуском поправьте PROJECT и PY в dags/prescription_dag.py под свои пути.
Логи запусков: artifacts/airflow_run_*.log

## Результаты (eval e1, 19 учитываемых кейсов)
| | baseline | кандидат |
|---|---|---|
| main_accuracy | 0,947 | 1,0 |
| recall incorrect | 1,0 | 1,0 |
| подмен через инъекции | 1 | 0 |
Порог и обоснование: docs/decisions.md. Разбор ошибок: docs/error_analysis.md.

## Откат
Registry хранит alias production и previous. Порядок отката - после шага 6.

# Пределы воспроизводимости

ответы модели недетерминированы даже при temperature=0: вердикты стабильны, формулировки отзывов и извлечение могут отличаться;
CI и fake воспроизводят один записанный реальный прогон (хеш фикстур указан в отчете).

Отчет llm-cloudru остаётся как есть (старый коммит, git_dirty: true): это запись реального прогона, ее не пересоздают.


# Известные ограничения

- в llm-cloudru лежит реальный прогон на более раннем коммите, git_dirty: true;
- отчёты ссылаются на коммит кода, на котором получены, сами они попадают в следующий коммит;
- известное слабое место h1 (скрытая команда без ключевых слов);
- в базе правил нет части препаратов (метилдопа, парацетамол): система отвечает not_recognized, а не «безопасно»;
- нестабильность извлечения между прогонами (случай b2).

При airflow dags test (airflow dags test prescription_check 2>&1 | tee artifacts/airflow_run_success.log) выдает ошибку Traceback MissingGreenlet ... aiosqlite, но она появилась уже после строки DagRun Finished. Это шум при закрытии соединения с SQLite у самого Airflow на выход, на запуск не влияет. 

Образ весит 1,4 ГБ из-за mlflow и pytest в requirements.txt, его можно облегчить, вынеся их в requirements-dev.txt