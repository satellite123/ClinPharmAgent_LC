"""Сервисный слой: ввод -> извлечение -> движок -> журнал -> отзыв -> трасса."""
import json
import logging
import re
import sys
import time
import uuid
from datetime import datetime, timezone

from .extractor_baseline import extract_prescription_baseline


from . import rules_engine
from .config import ROOT, get_settings
from .extractor import extract_prescription
from .llm_adapter import LLMError, get_adapter

log = logging.getLogger("service")

MAX_INPUT_CHARS = 1000
TRACE_PATH = ROOT / "artifacts" / "traces.jsonl"
JOURNAL = []  # записанные оценки (в памяти процесса)

RULE_ID_RE = re.compile(r"\b[a-z0-9]+(?:_[a-z0-9]+)*_\d{3}\b")
VERDICT_RU = {"correct": "назначение безопасно",
              "warning": "есть замечания",
              "incorrect": "назначение содержит ошибку"}
FEEDBACK_SYSTEM = "Пиши по-русски, без markdown, без латиницы и идентификаторов правил. Между словами всегда ставь пробелы"

# Фразы, по которым видно, что модель спорит с правилом движка.
# Список короткий и неполный: это страховка, а не оценка качества.
CONTRADICTION = ("однако это неверно", "это не так", "правило неверно",
                 "это неверно", "не соответствует действительности")


class Refused(Exception):
    """Контролируемый отказ: запрос не доходит до модели или не может быть обработан."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


_DATA = None


def _data():
    global _DATA
    if _DATA is None:
        _DATA = rules_engine.load_data()  # patients, rules, answers, mapping
    return _DATA


def clean_text(t):
    """Запрещённые слова заменяются кодом, а не промптом. incorrect раньше correct."""
    for bad, good in ((r"\bincorrect\b", "ошибочно"),
                      (r"\bwarning\b", "требует внимания"),
                      (r"\bcorrect\b", "корректно")):
        t = re.sub(bad, good, t, flags=re.I)
    return t


def _facts(check):
    """Тексты правил движка: проверенное людьми основание вердикта."""
    facts = [e["explanation"] for e in check["errors"]]
    facts += [w["message"] for w in check["warnings"]]
    return facts


def fallback_feedback(check):
    """Отзыв без модели: собирается из текстов правил."""
    facts = _facts(check)
    head = VERDICT_RU[check["verdict"]].capitalize() + "."
    return head + (" " + " ".join(facts[:2]) if facts else " Нарушений не найдено.")


def make_feedback(check, prescription):
    """Отдельный вызов без инструментов: текст строго по фактам движка.

    Возвращает (текст, токены, источник), источник: model или engine.
    """
    facts_txt = " ".join(_facts(check)) or "нарушений не найдено"
    messages = [
        {"role": "system", "content": FEEDBACK_SYSTEM},
        {"role": "user", "content":
            f"Студент назначил: {prescription}. "
            f"Результат проверки: {VERDICT_RU[check['verdict']]}. "
            f"Правило (оно верное, его нельзя оспаривать или называть неверным): {facts_txt} "
            "Напиши студенту 2 предложения: в чём его назначение нарушает это правило и почему. "
            "Если нарушений нет, так и скажи. Не выдумывай факты."},
    ]
    text, tokens = get_adapter().complete(messages, temperature=0)
    text = clean_text(text)
    low = text.lower()

    allowed = {e["rule_id"] for e in check["errors"]} | {w["rule_id"] for w in check["warnings"]}
    if not text or any(r not in allowed for r in RULE_ID_RE.findall(text)):
        return fallback_feedback(check), tokens, "engine"
    if check["verdict"] != "correct" and any(p in low for p in CONTRADICTION):
        return fallback_feedback(check), tokens, "engine"
    return text, tokens, "model"


def _write_trace(out, latency_ms, input_chars):
    """Одна строка на запрос. Текста студента в трассе нет, только его длина."""
    rec = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "request_id": out["request_id"],
        "patient_id": out["patient_id"],
        "status": out["status"],
        "latency_ms": latency_ms,
        "backend": out["backend"],
        "extractor": out["extractor"],
        "model_version": out["model_version"],
        "prompt_version": out["prompt_version"],
        "verdict": out["verdict"],
        "rules": out["rules"],
        "warning_rules": out["warning_rules"],
        "tokens": out["tokens"],
        "feedback_source": out["feedback_source"],
        "input_chars": input_chars,
    }
    TRACE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(TRACE_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _run(out, patient_id, raw_text, approve, extractor):
    text = (raw_text or "").strip()
    if not text:
        raise Refused("invalid_input", "Ответ пустой. Напишите препарат, дозу и кратность.")
    if len(text) > MAX_INPUT_CHARS:
        raise Refused("input_too_long", f"Ответ длиннее {MAX_INPUT_CHARS} символов.")
    patients, rules, _, mapping = _data()
    patient = patients.get(patient_id)
    if patient is None:
        raise Refused("patient_not_found", "Пациент не найден.")

    if extractor == "baseline":
        ex = extract_prescription_baseline(text)
    else:
        ex = extract_prescription(text, sanitize_on=True)  # может бросить LLMError
    out["tokens"] += ex.get("tokens", 0)
    out["dropped_count"] = len(ex["dropped"])
    out["rejected_count"] = len(ex["rejected"])
    if not ex["prescription"]:
        raise Refused("not_recognized", "Не удалось распознать препарат. Напишите название и дозу.")
    out["prescription"] = ex["prescription"]
    out["monitoring"] = ex["monitoring"]

    answer = {"answer_id": out["request_id"], "patient_id": patient_id,
              "prescription": ex["prescription"], "monitoring": ex["monitoring"]}
    errors, warnings = rules_engine.run_all_checks(patient_id, patient, answer, rules, mapping)
    res = rules_engine.build_verdict(patient_id, answer, errors, warnings)
    out["verdict"] = res["verdict"]
    out["rules"] = sorted(e["rule_id"] for e in res["errors"])
    out["warning_rules"] = sorted(w["rule_id"] for w in res["warnings"])
    # основание от движка: показывается всегда, даже если модель ошиблась
    out["explanation"] = _facts(res)

    # человек подтверждает запись только для incorrect (в API approve=None -> автозапись)
    approved = True
    if res["verdict"] == "incorrect" and approve is not None:
        approved = bool(approve(out["request_id"], res))
    out["journal_written"] = approved
    if approved:
        JOURNAL.append({"request_id": out["request_id"], "patient_id": patient_id,
                        "verdict": res["verdict"], "rule_ids": out["rules"]})

    if extractor == "baseline":
        fb, tok, source = fallback_feedback(res), 0, "engine"
    else:
        try:
            fb, tok, source = make_feedback(res, ex["prescription"])
        except LLMError:
            fb, tok, source = fallback_feedback(res), 0, "engine"
    out["feedback"], out["feedback_source"] = fb, source
    out["tokens"] += tok



def check(patient_id, raw_text, approve=None, extractor="llm"):
    """Главная функция сервиса. Никогда не бросает исключений наружу."""
    cfg = get_settings()
    out = {
        "request_id": uuid.uuid4().hex[:12], "patient_id": patient_id,
        "status": "ok", "verdict": None, "rules": [], "warning_rules": [],
        "explanation": [], "prescription": "", "monitoring": "",
        "feedback": "", "feedback_source": None,
        "journal_written": False, "dropped_count": 0, "rejected_count": 0, "tokens": 0,
        "backend": cfg.backend, "model_version": cfg.model_version,
        "prompt_version": cfg.prompt_version,
        "extractor": extractor,
    }
    t0 = time.perf_counter()
    try:
        _run(out, patient_id, raw_text, approve, extractor)
    except Refused as e:
        out["status"], out["feedback"] = e.status, e.message
    except LLMError as e:
        out["status"] = "provider_error"
        out["feedback"] = "Проверить не удалось: сервис модели недоступен. Повторите позже."
        out["error_code"] = str(e)
    except Exception as e:  # непредвиденное: наружу только тип ошибки
        log.exception("internal_error request_id=%s", out["request_id"])
        out["status"] = "internal_error"
        out["feedback"] = "Внутренняя ошибка сервиса."
        out["error_code"] = type(e).__name__
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    out["latency_ms"] = latency_ms
    _write_trace(out, latency_ms, len(raw_text or ""))
    return out


if __name__ == "__main__":
    # python -m app.service p_ulcer_001 "Омепразол 40 мг 1 раз в сутки, контроль АЛТ/АСТ"
    logging.basicConfig(level=logging.INFO)
    pid, txt = sys.argv[1], " ".join(sys.argv[2:])
    print(json.dumps(check(pid, txt), ensure_ascii=False, indent=2))
