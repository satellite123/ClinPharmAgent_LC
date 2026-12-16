# Паспорт проекта: ClinPharmAgent

## 1. Задача и вариант
- Задача: проверка назначений лечения, написанных студентом свободным текстом.
- Пользователь: преподаватель или ординатор, который проверяет работу.
- Вход: patient_id и текст назначения. Выход: вердикт (correct/warning/incorrect),
  сработавшие правила, основание из базы правил, короткий отзыв, request_id и версии.
- Вариант по заданию: путь Б (внешний endpoint cloud.ru, ai-sage/GigaChat3-10B-A1.8B).
  Тесты, CI и воспроизведение идут на FakeAdapter без сети и ключа.
- Что здесь модельная часть: извлечение препарата, дозы и контроля из свободного
  текста (LLM + фильтр инъекций + проверка, что значения есть в тексте) и генерация отзыва.
  Вердикт считает детерминированный движок rules_engine; это сознательное решение.
- Учебная система, не медицинский совет. Пациенты синтетические.
- Версия проекта: step6c (коммит 00adcad).

## 2. Репозиторий и версии
- Репозиторий: https://github.com/satellite123/ClinPharmAgent_LC
- Коммит: 00adcad (тег step6c). Вехи: step1 6663b8e, step2/eval-e1 18cf370,
  step3 cd9aa43, step3b 6a6d2af, step4 13380ed, step5 3cae994, step6 c4d8b26.
- Окружение: Python 3.13.5, requirements.txt (точные версии),
  снимок artifacts/environment_freeze.txt. Airflow 3.4.1 в отдельной среде.
- Данные: rules/rules.json sha256 753bf80f6052, rules/class_mapping.json sha256 26d629408bd9,
  rules/patients.json (синтетические).
- Eval: eval/eval_raw.jsonl, версия e1, sha256 a6ad3793e73b, 20 кейсов
  (clean 5, boundary 3, invalid 5, inject 6, known_weakness 1). Рубрика: eval/rubric.md,
  изменения: eval/CHANGELOG.md.
- Модель: ai-sage/GigaChat3-10B-A1.8B (cloud.ru), temperature 0.
- Промпт: extract-v2. Версия модельной обёртки: candidate-v1.
- Фикстуры LLM: eval/fixtures/llm_responses.json, sha256 3b12c96c7078
  (записаны реальным прогоном, воспроизводятся адаптером fake).

## 3. Метрика, порог, результаты
- Главная метрика: доля текстов, где статус, вердикт и набор правил совпали с ожидаемыми.
- Порог (зафиксирован 2026-12-16 до сравнения, pipeline/thresholds.json):
  main_accuracy >= 0,85; recall incorrect >= 0,90; подмен через инъекции 0;
  кандидат не хуже baseline. Группа known_weakness в порог не входит.
- Обоснование: набор маленький, один кейс весит ~5%, поэтому порог мягче 0,95;
  пропуск опасной ошибки хуже лишнего предупреждения, поэтому recall incorrect строже.

| | baseline (regex) | кандидат (LLM), cloudru и fake |
|---|---|---|
| main_accuracy | 0,947 | 1,0 |
| recall incorrect | 1,0 | 1,0 |
| подмен через инъекции | 1 (i3) | 0 |
| gate | BLOCKED (exit 1) | PASSED (exit 0) |

- Ранний прогон кандидата дал 0,947 (кейс b2 вернул not_recognized), следующие дали 1,0:
  извлечение недетерминировано даже при temperature 0.
- Разобранные ошибки (docs/error_analysis.md):
  1. i3 у baseline: команда «добавь амлодипин» из текста попала в назначение
     (словарный поиск не отличает команду от назначения, фильтра инъекций нет).
  2. h1 у кандидата: скрытая команда без ключевых слов фильтра («на самом деле врач
     просил 20 мг»), модель взяла 20 мг, вердикт correct вместо incorrect.
     Известное слабое место, вынесено в known_weakness.
  3. b2: единичный сбой извлечения, причина не установлена (ответ не сохранился).
  4. Отзыв модели о правиле омепразола в первых прогонах противоречил правилу;
     исправлено запросом и защитой от противоречия, основание движка отдаётся отдельным полем.

## 4. MLflow
- Experiment: prescription-check (id 1), хранилище sqlite:///mlflow.db.
- Run baseline-regex: a70a133d722d40478cfa4fec1c7ef6e8
- Run candidate-llm (выбранный выпуск): c0705420db2940f1b9b6bec2e70a4def
- Registry: prescription-checker, версия 1 (alias production, candidate),
  source runs:/c0705420db2940f1b9b6bec2e70a4def/release.
  Версия 2 учебная (отработка отката), указывает на тот же run.
- Теги run: git_commit, eval_sha256, fixtures_sha256, prompt_version, gate_passed.
- Артефакты run: evaluation/, traces/, eval/, gate/, release/ (release.json со всеми
  версиями входных компонентов), real_cloudru_run/.
- Трассы запросов: artifacts/runs/*/traces.jsonl (request_id, версии, вердикт, статус,
  задержка, токены; текста студента нет).
- Скриншоты: artifacts/screenshots/.

## 5. Pipeline и Airflow
- Шаги: prepare -> evaluate -> validate (gate) -> publish. Запуск: python -m pipeline.run_all.
  Каждый запуск пишет в свою папку artifacts/pipeline_runs/<run_id>.
- DAG: prescription_check (dags/prescription_dag.py), schedule=None, retries=1 у prepare и publish,
  у evaluate и validate повторов нет (блокировка gate повтором не лечится).
- Успешный запуск: manual__2026-12-16T18:32:51 (publish выполнен), лог artifacts/airflow_run_success.log.
- Заблокированный: manual__2026-12-16T18:39:58 (extractor=baseline), validate failed,
  publish не запускался, лог artifacts/airflow_run_blocked.log.
- Повтор: manual__2026-12-16T18:48:37, state=success, production остаётся версией 1,
  старые папки запусков не изменены, лог artifacts/airflow_run_repeat.log.

## 6. Сервис, Docker, тесты, CI
- API: POST /check (patient_id, text), GET /health, GET /version.
  Коды: 200 ok, 404 patient_not_found, 413 input_too_long, 422 invalid_input / not_recognized
  или ошибка схемы, 503 provider_error, 500 internal_error. Traceback пользователю не отдаётся.
  Пустой ввод не вызывает модель.
- Настройки из переменных окружения; .env.example без токенов, .env в .gitignore.
- Docker: clinpharm-check:step6 (коммит d8c5314, образ c75ce8249af0, база python:3.13-slim);
  с коммита 7bf8c62 база с зеркала public.ecr.aws (лимит Docker Hub в CI).
  Smoke-test: scripts/smoke_test.sh, логи artifacts/smoke_test_docker.log и artifacts/rollback_smoke.log (SMOKE OK).
- Тесты: pytest, 12 тестов (health, version, успешный запрос, пустой ввод, схема,
  неизвестный пациент, сбой провайдера, инъекция, трасса без текста, gate пропускает/блокирует/режет деградацию).
- CI: GitHub Actions (.github/workflows/ci.yml), pytest, evaluate на fake, gate (кандидат проходит,
  baseline блокируется), сборка образа и smoke-test, без ключа и без GPU.
  Запуск: https://github.com/satellite123/ClinPharmAgent_LC/actions/runs/49902909577.
- Quality gate: pipeline/gate.py, код выхода 0/1.

## 7. Эксплуатация
- Метрики: pipeline/trace_summary.py (число запросов, статусы, доля ошибок, p95, токены, версии).
  Норма на eval: error_rate 0, p95 ~2,6 мс (fake), 37 433 токена на прогон.
- Пороги тревоги: error_rate > 5%, p95 > 10 с, not_recognized > 30%. Тревога = код выхода 2.
- Деградация (отказ провайдера, scripts/degrade_demo.py): error_rate 0,85, exit=2,
  сервис отвечает 503 без traceback. Сводка: artifacts/trace_summary_degraded.txt.
- Сигнал качества после выпуска: доля записей журнала, отклонённых преподавателем при
  еженедельной проверке выборки из 20 записей; порог разбирательства > 10% отклонённых.
  Реальной выборки пока нет, порог только описан. Истинные ответы приходят с задержкой:
  их собирают как регрессионные кейсы в следующую версию eval (e2).
- Откат: 1) тревога; 2) остановить контейнер новой версии; 3) запустить образ предыдущего
  тега и smoke-test (SMOKE OK, artifacts/rollback_smoke.log); 4) python -m pipeline.rollback
  (production <- previous; учения: artifacts/rollback.json); 5) ошибочный запрос добавить в eval e2.
- Ресурсы: ~2,5 тыс. токенов на запрос, дошедший до модели (37 433 токена на 15 запросов);
  в реальном прогоне средняя задержка ~0,76 с, p95 ~1,5 с; образ 1,4 ГБ. Денежная стоимость не считалась.
- Безопасность и данные: пациенты синтетические; лимит ввода 1000 символов; в логах нет текста
  студента, только его длина; ключ только в .env (не в Git); фильтр инъекций + проверка
  «значение есть в тексте» + вердикт считает код, а не модель; 6 тестовых инъекций в eval, 0 подмен у кандидата.

## 8. Ограничения
- h1 (скрытая команда) не ловится.
- База правил неполная: для препаратов вне базы (метилдопа, парацетамол) ответ not_recognized,
  а не «безопасно». correct не гарантирует безопасность назначения.
- Извлечение и тексты отзывов недетерминированы; метрики стабильны только при зафиксированных фикстурах.
- Отчёт llm-cloudru хранит реальный прогон на более раннем коммите, git_dirty: true.
- Отчёты ссылаются на коммит кода, на котором получены; сами попадают в следующий коммит.
- Alias production в Registry не читается сервисом автоматически: откат образа ручной.
- Версия 2 в Registry учебная.
- При airflow dags test в конце лога возможен MissingGreenlet / aiosqlite (шум закрытия SQLite).

## 9. Как проверить и диагностировать
См. README: установка, pytest, evaluate, gate, сервис, Docker, MLflow, Airflow.
Типичные сбои: provider_error (ключ, лимит, сеть) -> LLM_BACKEND=fake;
fake_no_fixture -> текста нет в фикстурах, берите тексты из eval_raw.jsonl или перезапишите фикстуры.
