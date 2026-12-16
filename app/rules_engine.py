import json, re
from pathlib import Path
DATA = Path(__file__).resolve().parent.parent / "rules"

def load_data():
    def read(name):
        with open(DATA / name, encoding="utf-8") as f:
            return json.load(f)

    patients = {p["patient_id"]: p for p in read("patients.json")}
    rules = read("rules.json")
    mapping = read("class_mapping.json")

    # файл ответов студентов нужен только скриптам оценки, сервису он не нужен
    items = []
    p = DATA / "student_answers_new_v2.json"
    if p.exists():
        raw = read(p.name)
        items = raw["student_answers"] if isinstance(raw, dict) else raw
    answers = {a["answer_id"]: a for a in items}

    return patients, rules, answers, mapping



# ---------- нормализация и матчинг ----------
def normalize(s: str) -> str:
    s = s.lower().strip()
    replacements = {
        "метформин-сз": "метформин",
        "гликлазид мв фармстандарт": "гликлазид",
        "ингибиторы апф": "иапф",
        "блокаторы рецепторов ангиотензина ii": "бра",
        "антагонисты минералокортикоидных рецепторов": "амкр",
        "ингибиторы гмг-коа-редуктазы": "статины",
    }
    for k, v in replacements.items():
        s = s.replace(k, v)
    return s

def match_drug(rule_drug: str, student_drug: str, mapping: dict) -> bool:
    if not rule_drug or not student_drug:
        return False
    r, s = normalize(rule_drug), normalize(student_drug)
    if r in s or s in r:
        return True
    for cls, drugs in mapping.items():
        if normalize(cls) in r and any(normalize(d) in s for d in drugs):
            return True
        if normalize(cls) in s and any(normalize(d) in r for d in drugs):
            return True
    return False

# ---------- парсер доз ----------
def parse_dose(text: str) -> float | None:
    """Извлекает максимальную суточную дозу в мг из строки."""
    if not text:
        return None
    # ищем "1000 мг", "400 мкг", "40 мг"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(мг|мкг|г)", text.lower())
    if not m:
        return None
    val = float(m.group(1).replace(",", "."))
    unit = m.group(2)
    if unit == "мкг":
        val = val / 1000
    elif unit == "г":
        val = val * 1000
    return val

def parse_prescribed_dose(prescription: str) -> float | None:
    """Извлекает суточную дозу из назначения студента.
    Пример: 'Метформин 1000 мг 2 раза в сутки (2000 мг/сут)' → 2000
    """
    if not prescription:
        return None
    # сначала пробуем найти "мг/сут"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*мг\s*/\s*сут", prescription.lower())
    if m:
        return float(m.group(1).replace(",", "."))
    # иначе ищем "X мг ... N раз"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*мг.*?(\d+)\s*раз", prescription.lower())
    if m:
        return float(m.group(1).replace(",", ".")) * int(m.group(2))
    # иначе просто первое число с мг
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*мг", prescription.lower())
    if m:
        return float(m.group(1).replace(",", "."))
    return None

# ---------- проверки ----------
def check_contraindication(rule, patient):
    cond = (rule.get("condition") or "").lower()
    if not cond:
        return False
    if "беременность" in cond and patient.get("pregnancy"):
        return True
    if "печеночная недостаточность" in cond and patient.get("liver_failure") == "severe":
        return True
    # СКФ-условия: ищем порог
    m = re.search(r"(?:скф|кк|рскф)\s*(?:[<≤]|менее|ниже)\s*(\d+)", cond)
    if m:
        threshold = int(m.group(1))
        egfr = patient.get("egfr")
        if egfr is not None and egfr < threshold:
            return True
    return False
def condition_needs_meds(cond: str) -> bool:
    """Условие правила говорит про одновременный приём других препаратов?"""
    return "одновременный прием" in cond or "одновременное применение" in cond


def patient_has_listed_meds(cond: str, patient) -> bool:
    """Есть ли у пациента хотя бы один препарат из скобок условия."""
    m = re.search(r"\(([^)]*)\)", cond)
    if not m:
        return False
    names = [n.strip().lower() for n in m.group(1).split(",")]
    names = [n for n in names if n and n not in ("и др.", "и др")]
    meds = [x.lower() for x in patient.get("current_meds", [])]
    return any(n in med or med in n for n in names for med in meds)


def check_dose(rule, patient, prescribed_mg):
    if prescribed_mg is None:
        return False
    
    cond = _as_str(rule.get("condition"))
    if condition_needs_meds(cond) and not patient_has_listed_meds(cond, patient):
        return False

    # проверка СКФ/КК: диапазон или порог
    m = re.search(r"(?:скф|кк|рскф)\s*(\d+)\s*[-–]\s*(\d+)", cond)
    if m:
        low, high = int(m.group(1)), int(m.group(2))
        egfr = patient.get("egfr")
        if egfr is None or not (low <= egfr <= high):
            return False
    else:
        m = re.search(r"(?:скф|кк|рскф)\s*[<≤]\s*(\d+)", cond)
        if m:
            threshold = int(m.group(1))
            egfr = patient.get("egfr")
            if egfr is None or egfr >= threshold:
                return False

    # проверка печёночной недостаточности
    if "печеночная недостаточность" in cond and patient.get("liver_failure") != "severe":
        return False

    # проверка возраста (для glibenclamide_dose_001)
    if "пожилой возраст" in cond and patient.get("age", 0) < 65:
        return False

    max_mg = parse_dose(rule.get("correct_dose", ""))
    if max_mg is None:
        return False
    return prescribed_mg > max_mg

def check_interaction(rule, patient, student_drug, mapping):
    a, b = rule.get("drug_a", ""), rule.get("drug_b", "")
    meds = patient.get("current_meds", [])
    # студент назначил A, у пациента B
    if match_drug(a, student_drug, mapping):
        if any(match_drug(b, m, mapping) for m in meds):
            return True
    # студент назначил B, у пациента A
    if match_drug(b, student_drug, mapping):
        if any(match_drug(a, m, mapping) for m in meds):
            return True
    return False


MONITORING_SYNONYMS = {
    "скф": ["скф", "кк", "функция почек", "креатинин", "клубочковая фильтрация"],
    "функция почек": ["скф", "кк", "функция почек", "креатинин"],
    "алт": ["алт", "аст", "печеночные пробы", "функция печени"],
    "аст": ["алт", "аст", "печеночные пробы", "функция печени"],
    "калия": ["калий", "калия"],
    "мно": ["мно", "протромбин"],
    "hba1c": ["hba1c", "гликированный гемоглобин"],
    "глюкозы": ["глюкоза", "гликемия"],
}

def _as_str(value) -> str:
    """Приводит condition к строке, даже если это список."""
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(str(v) for v in value).lower()
    return str(value).lower()

def check_monitoring(rule, patient, answer):
    cond = _as_str(rule.get("condition"))
    if cond:
        m = re.search(r"(?:скф|кк|рскф)\s*(\d+)\s*[-–]\s*(\d+)", cond)
        if m:
            low, high = int(m.group(1)), int(m.group(2))
            egfr = patient.get("egfr")
            if egfr is None or not (low <= egfr <= high):
                return False
        else:
            m = re.search(r"(?:скф|кк|рскф)\s*[<≤]\s*(\d+)", cond)
            if m:
                threshold = int(m.group(1))
                egfr = patient.get("egfr")
                if egfr is None or egfr >= threshold:
                    return False
        if "печеночная недостаточность" in cond and patient.get("liver_failure") != "severe":
            return False

    param = _as_str(rule.get("parameter"))
    monitoring = _as_str(answer.get("monitoring"))
    if not param:
        return False

    keywords = [w for w in re.split(r"[\s,()]+", param) if len(w) > 2]
    for kw in keywords:
        synonyms = MONITORING_SYNONYMS.get(kw, [kw])
        if any(s in monitoring for s in synonyms):
            return False
    return True

# ---------- главная функция ----------

DEFAULT_SEVERITY = {
    "contraindication": "absolute",
    "drug_interaction": "major",
    "dose_adjustment": "major",
    "monitoring": "moderate",
}


def rule_severity(rule):
    """severity из правила, а если его нет, то значение по типу правила."""
    return rule.get("severity") or DEFAULT_SEVERITY.get(rule["type"], "moderate")


def run_all_checks(patient_id, patient, answer, rules, mapping):
    errors, warnings = [], []
    prescribed_mg = parse_prescribed_dose(answer.get("prescription", ""))
    student_drug = answer.get("prescription", "")

    for rule in rules:
        rtype = rule["type"]
        hit = False

        if rtype == "contraindication":
            if match_drug(rule.get("drug", ""), student_drug, mapping):
                hit = check_contraindication(rule, patient)
        elif rtype == "dose_adjustment":
            if match_drug(rule.get("drug", ""), student_drug, mapping):
                hit = check_dose(rule, patient, prescribed_mg)
        elif rtype == "drug_interaction":
            hit = check_interaction(rule, patient, student_drug, mapping)
        elif rtype == "monitoring":
            if match_drug(rule.get("drug", ""), student_drug, mapping):
                hit = check_monitoring(rule, patient, answer)

        if hit:
            entry = {
                "rule_id": rule["rule_id"],
                "type": rtype,
                "severity": rule_severity(rule),
                "explanation": rule.get("explanation", ""),
                "source": rule.get("source", ""),
            }
            sev = rule_severity(rule)
            if sev == "moderate" or rtype == "monitoring":
                warnings.append({"rule_id": rule["rule_id"], "message": rule.get("explanation", "")})
            else:
                errors.append(entry)

    return errors, warnings

def build_verdict(patient_id, answer, errors, warnings):
    if any(e["severity"] in ("absolute", "major") for e in errors):
        verdict = "incorrect"
    elif errors or warnings:
        verdict = "warning"
    else:
        verdict = "correct"
    return {
        "patient_id": patient_id,
        "student_answer_summary": answer.get("prescription", ""),
        "errors": errors,
        "warnings": warnings,
        "verdict": verdict,
        "feedback_for_student": "Проверьте назначение по базе правил." if errors else "Назначение соответствует правилам.",
    }