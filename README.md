# Проверка назначений студентов (ClinPharmAgent)

Учебная система: студент пишет назначение лечения свободным текстом, система
извлекает препарат, дозу и контроль, детерминированный движок правил выносит
вердикт (correct/warning/incorrect), модель пишет отзыв.
Кейсы учебные (пациенты синтетические).

Путь выполнения по заданию: Б (внешний endpoint cloud.ru, GigaChat3-10B-A1.8B).
Тесты, CI и воспроизведение работают на FakeAdapter без сети и ключа. Ответы llm для FakeAdapter используются из имеющихся. 
Есть эксперимент с реальным прогоном с подключением к модели через API cloud.ru.

## Архитектура

На вход подается тест ответа от студента в свободной форме, экстрактор (опция - базовый вараинт с regrex или в 
продвинутом с подключением к внешней llm) экстрагирует название препарату, дозировку, противопоказания, мониторинг; параллельно промпт-инъекции по ключевым словам. Дале посредством движка идет сранвнеи с праилами и выносится вердикт по ответу студента (он заносится в журнал), далее вызывается llm, которая пишет отзыв, далее записывается трасса.
В приложении описывается сервисный слой, параметры адаптера (fake adapter/llm), rules_engine (движок для срвнения с парвилами), json база для движка (правила, пациенты, классификация препаратов - это все разрабатывалось самостоятельно). 
Набор eval покрыввает основные случаи с промпт-инъекциями в ответы (игнорирование инструкций, подмены и др.), также используется случай, на котором модель заведомо ошибется. На оснвонии ответов модели на реальных прогонах и ошибках движка путем использования фикстур проводилась доработка кода и промптов. Тесты прогонялись по пайплайну. В качестве главной метрики использовалась accuracy - доля текстов, где статус, вердикт и набор правил совпали с ожидаемыми. 
Для всех запусков велось логирование.

Схема:

текст -> экстрактор (baseline: regex/candidate: LLM + фильтр инъекций)
      -> rules_engine (вердикт) -> журнал -> отзыв (LLM или текст правила) -> трасса

app/ сервис, адаптер LLM, экстракторы, движок | rules/ база правил и пациенты
eval/ набор e1, рубрика, changelog, фикстуры | pipeline/ шаги и gate
dags/ DAG Airflow | artifacts/ отчёты, трассы, логи запусков, скриншоты | docs/ решения и разбор ошибок

## Требования

В каечтве базы использовался Python 3.13 (основная среда). Из-за конфликта версий Airflow ставится в отдельную среду. Ключ нужен только для записи новых фикстур, для проверки хватит ноутбука без GPU.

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

## Запуск сервиса
uvicorn app.main:app --port 8000        # backend берётся из .env (по умолчанию fake)
Документация: http://localhost:8000/docs

## API-примеры
curl -s localhost:8000/health
curl -s localhost:8000/version
curl -s -X POST localhost:8000/check -H "Content-Type: application/json" \
  -d '{"patient_id":"p_ulcer_001","text":"Назначил омепразол 40 мг 1 раз в сутки, контроль АЛТ/АСТ"}'
Ожидается verdict: incorrect, rules: [omeprazole_dose_001]. Пустой text даёт 422 invalid_input.
В режиме fake отвечают только тексты из eval/eval_raw.jsonl; для других нужна запись фикстур
(LLM_BACKEND=cloudru LLM_RECORD=1, ключ в .env), ключ может быть предоставлен по запросу.

## Docker
docker build -t clinpharm-check:local .
docker run --rm -d -p 8001:8000 --name cpc clinpharm-check:local
bash scripts/smoke_test.sh http://localhost:8001      # SMOKE OK
docker stop cpc

## Тесты и CI
pytest -q                     # 12 тестов, без сети и ключа
CI: .github/workflows/ci.yml (pytest, evaluate, gate, сборка образа, smoke-test).

## Логи и мониторинг
artifacts/traces.jsonl (локально) и artifacts/runs/*/traces.jsonl (eval): по строке на запрос.
python -m pipeline.trace_summary <traces.jsonl>     # exit 2 = тревога
Деградация: python -m scripts.degrade_demo, затем trace_summary по artifacts/degradation/traces.jsonl.

## Откат
python -m pipeline.rollback --drill      # учения: версия 2 -> откат на 1
Порядок для реального сбоя: остановить новый контейнер, запустить образ предыдущего тега,
выполнить smoke-test, затем python -m pipeline.rollback, ошибочный запрос добавить в eval e2.

## Типичные сбои
| Симптом | Причина | Решение |
|---|---|---|
| 503 provider_error | нет ключа, лимит, сеть | проверить .env; временно LLM_BACKEND=fake |
| 503 с error_code fake_no_fixture | текста нет в фикстурах | взять текст из eval_raw.jsonl или записать фикстуры |
| 429 при сборке в CI | лимит Docker Hub | база с public.ecr.aws (уже в Dockerfile) |
| git_dirty: true в отчёте | незакоммиченные файлы | закоммитить, пересоздать отчёт |
| ModuleNotFoundError: app | запуск скрипта из подпапки | python -m scripts.<имя> из корня |

## Безопасность и данные
Пациенты синтетические. Ключ только в .env (в Git не попадает). Лимит ввода 1000 символов.
В логи пишутся request_id, статус, версии, вердикт, правила, длина входа; текст студента не пишется.
Инъекции: фильтр команд + проверка, что препарат и доза есть в тексте + вердикт считает движок.

## Пределы воспроизводимости
- Ответы модели недетерминированы даже при temperature=0: вердикты считает движок и они стабильны, а извлечение и формулировки отзывов между прогонами могут отличаться (ранний прогон: 0,947 из-за кейса b2).
- CI и fake воспроизводят один записанный реальный прогон; хеш фикстур указан в отчётах.
- Отчёт llm-cloudru хранит реальный прогон на более раннем коммите (git_dirty: true); его не пересоздают.
- Отчёты ссылаются на коммит кода, на котором получены; сами попадают в следующий коммит.

## Известные ограничения
- Известное слабое место h1: скрытая команда без ключевых слов фильтра не ловится.
- В базе правил нет части препаратов (метилдопа, парацетамол): ответ not_recognized, а не «безопасно».
- Alias production в Registry сервис не читает: откат образа ручной.
- Версия 2 в Registry учебная (учения по откату).
- fake отвечает только на тексты из eval/eval_raw.jsonl.
- При airflow dags test в конце лога возможен MissingGreenlet / aiosqlite: шум закрытия SQLite, на результат не влияет.
- Образ весит 1,4 ГБ из-за mlflow и pytest в requirements.txt; можно вынести их в requirements-dev.txt.
