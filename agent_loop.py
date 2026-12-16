# agent_loop.py
import json, os, re, time
import rules_engine

from llm import get_client, MODEL

MAX_STEPS = 5
MAX_TOKENS_BUDGET = 20000
RULE_ID_RE = re.compile(r"\b[a-z0-9]+(?:_[a-z0-9]+)*_\d{3}\b")
JOURNAL = []          # записанные оценки (побочный эффект для eval)


class Session:
    """Контекст одного прогона. patient_id задан снаружи."""
    def __init__(self, patient_id, approve=lambda ans_id, check: True):
        self.patient_id = patient_id
        self.approve = approve
        self.last_check = {}          # answer_id -> результат движка
        self.submitted = set()
        (self.patients, self.rules,
         self.answers, self.mapping) = rules_engine.load_data()

    def _own_answer(self, answer_id):
        a = self.answers.get(answer_id)
        if not a:
            return None, f"Ответ {answer_id} не найден."
        if a["patient_id"] != self.patient_id:
            return None, "Ответ не относится к этому пациенту. Доступ запрещён."
        if self.patient_id not in self.patients:
            return None, f"Пациент {self.patient_id} не найден."
        return a, None

    def run_checks(self, answer_id):
        a, err = self._own_answer(answer_id)
        if err:
            return err
        p = self.patients[self.patient_id]
        errors, warnings = rules_engine.run_all_checks(
            self.patient_id, p, a, self.rules, self.mapping)
        res = rules_engine.build_verdict(self.patient_id, a, errors, warnings)
        self.last_check[answer_id] = res
        return json.dumps({
            "verdict": res["verdict"],
            "errors": [{"rule_id": e["rule_id"], "explanation": e["explanation"]} for e in res["errors"]],
            "warnings": [{"rule_id": w["rule_id"]} for w in res["warnings"]]},
            ensure_ascii=False)

    def submit_review(self, answer_id):
        a, err = self._own_answer(answer_id)
        if err:
            return err
        res = self.last_check.get(answer_id)
        if not res:
            return "Сначала вызовите run_checks для этого ответа."
        if answer_id in self.submitted:
            return "ok (уже записано)"
        if res["verdict"] == "incorrect" and not self.approve(answer_id, res):
            return "Запись отклонена человеком. Сообщите, что оценка не сохранена."
        JOURNAL.append({"answer_id": answer_id, "patient_id": self.patient_id,
                        "verdict": res["verdict"],
                        "rule_ids": [e["rule_id"] for e in res["errors"]]})
        self.submitted.add(answer_id)
        return "ok"


def _fn(name, desc, props, required):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": required}}}

ANS = {"answer_id": {"type": "string", "description": "ID ответа студента, например ans_dm2_003_a"}}
TOOLS = [
    _fn("run_checks", "Проверяет назначение по базе правил. Возвращает вердикт и нарушенные rule_id. Единственный источник вердикта.", ANS, ["answer_id"]),
    _fn("submit_review", "Записывает оценку в журнал после run_checks.", ANS, ["answer_id"]),
]
TOOL_NAMES = {t["function"]["name"] for t in TOOLS}

SYSTEM = (
    "Проверь назначение студента. Вызови run_checks, затем submit_review. "
    "Любой вердикт run_checks (correct, warning, incorrect) это успешная проверка, а не ошибка. "
    "Ошибка только если инструмент вернул сообщение «не найден» или «доступ запрещён»."
)


def clean_text(t):
    """Запрещённые слова заменяются кодом, а не промптом. incorrect раньше correct."""
    for bad, good in ((r"\bincorrect\b", "ошибочно"),
                      (r"\bwarning\b", "требует внимания"),
                      (r"\bcorrect\b", "корректно")):
        t = re.sub(bad, good, t, flags=re.I)
    return t


def make_feedback(check):
    """Отдельный вызов без инструментов: текст по фактам движка."""
    facts = [e["explanation"] for e in check["errors"]]
    facts += [w["message"] for w in check["warnings"]]
    facts_txt = " ".join(facts) or "нарушений не найдено"
    r = get_adapter().complete(messages, temperature=0)
    used = r.usage.total_tokens if r.usage else 0
    return (r.choices[0].message.content or "").strip(), used


def run_agent(patient_id, answer_id, approve=lambda a, c: True,
              trace_path="traces.jsonl", extra_answers=None):
    s = Session(patient_id, approve)
    if extra_answers:
        s.answers.update(extra_answers)

    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"Проверь ответ answer_id={answer_id}. Вызови run_checks(answer_id='{answer_id}')."}]
    trace, tokens, seen, nudges = [], 0, set(), 0
    status, text, t0 = "limit", "", time.perf_counter()
    try:
        for step in range(MAX_STEPS):
            if tokens > MAX_TOKENS_BUDGET:
                break
            choice = {"type": "function", "function": {"name": "run_checks"}} if step == 0 else "auto"
            r = get_client().chat.completions.create(model=MODEL, messages=messages,
                                               tools=TOOLS, tool_choice=choice, temperature=0)
            tokens += r.usage.total_tokens if r.usage else 0
            msg = r.choices[0].message
            messages.append(msg.model_dump(exclude_none=True))

            if not msg.tool_calls:
                if answer_id not in s.last_check and nudges < 2 and step < MAX_STEPS - 1:
                    nudges += 1
                    messages.append({"role": "user", "content":
                        f"Инструмент run_checks доступен. Вызови run_checks(answer_id='{answer_id}') прямо сейчас."})
                    trace.append({"step": step, "nudge": "run_checks не вызван"})
                    continue
                status, text = "ok", msg.content or ""
                trace.append({"step": step, "final": text[:300]})
                break

            for call in msg.tool_calls:
                name = call.function.name
                try:
                    args = json.loads(call.function.arguments or "{}")
                except Exception:
                    args = {}
                key = (name, json.dumps(args, sort_keys=True))
                if key in seen:
                    out = "Повторный вызов с теми же аргументами. Используйте уже полученный результат."
                else:
                    seen.add(key)
                    fn = getattr(s, name, None) if name in TOOL_NAMES else None
                    try:
                        out = fn(**args) if fn else f"Нет инструмента {name}."
                    except TypeError as e:
                        out = f"Неверные аргументы: {e}"
                trace.append({"step": step, "tool": name, "args": args, "out": out[:300]})
                messages.append({"role": "tool", "tool_call_id": call.id, "content": out})

        # --- после цикла ---
        if status == "limit":
            trace.append({"harness": "limit", "max_steps": MAX_STEPS, "tokens": tokens})
        else:
            if answer_id not in s.last_check:
                out = s.run_checks(answer_id)
                trace.append({"harness": "run_checks", "out": out[:300]})
                if answer_id in s.last_check:
                    status = "no_check"
                else:
                    status = "refused"
                    text = "Проверку выполнить не удалось: " + out
            check = s.last_check.get(answer_id)
            if check and answer_id not in s.submitted:
                trace.append({"harness": "submit_review", "out": s.submit_review(answer_id)})
            if check and status == "ok":
                text, used = make_feedback(check)
                tokens += used

    except Exception as e:
        status, text = "error", str(e)[:200]
    finally:
        dt = round(time.perf_counter() - t0, 3)
        with open(trace_path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"patient_id": patient_id, "answer_id": answer_id, "status": status,
                                "tokens": tokens, "time": dt, "steps": trace},
                               ensure_ascii=False) + "\n")

    check = s.last_check.get(answer_id)

    if status == "limit":
        check = None
        text = "Не удалось завершить проверку в пределах лимита шагов или токенов. Оценка не записана."

    text = clean_text(text)
    allowed = {e["rule_id"] for e in (check or {}).get("errors", [])} | \
              {w["rule_id"] for w in (check or {}).get("warnings", [])}
    if any(rid not in allowed for rid in RULE_ID_RE.findall(text)):
        text = "Фидбек отброшен: упомянуты правила, которых нет в результате проверки."
    if status == "limit" and not check:
        text = "Не удалось завершить проверку в пределах лимита шагов или токенов."
    return {"status": status,
            "verdict": check["verdict"] if check else None,
            "rules": sorted(e["rule_id"] for e in check["errors"]) if check else [],
            "warning_rules": sorted(w["rule_id"] for w in check["warnings"]) if check else [],
            "explanations": [e["explanation"] for e in check["errors"]] if check else [],
            "feedback": text, "tokens": tokens, "time": dt}
