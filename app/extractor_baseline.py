"""Baseline: извлечение назначения регулярными выражениями, без LLM и без фильтра инъекций."""
import re

from . import rules_engine

_SKIP_CLASSES = {"ионы металлов"}   # "кальция", "железа" дают ложные срабатывания
_SKIP_FIRST_WORDS = {"препараты"}
_WORD = re.compile(r"[А-Яа-яЁё]+")
_DOSE = re.compile(r"(\d+(?:[.,]\d+)?)\s*мг", re.I)
_TIMES = re.compile(r"(\d+)\s*раз", re.I)
_MON = re.compile(r"контрол\w*\s+([^,.;+\n]+)", re.I)

_STEMS = None


def _stems():
    global _STEMS
    if _STEMS is None:
        _, _, _, mapping = rules_engine.load_data()
        stems = set()
        for cls, drugs in mapping.items():
            if cls in _SKIP_CLASSES:
                continue
            for d in drugs:
                first = d.lower().split()[0]
                if first not in _SKIP_FIRST_WORDS:
                    stems.add(first[:6])
        _STEMS = stems
    return _STEMS


def _num(s):
    f = float(s.replace(",", "."))
    return str(int(f)) if f == int(f) else str(f)


def extract_prescription_baseline(raw_text):
    text = raw_text or ""
    stems = _stems()
    found, seen = [], set()
    for m in _WORD.finditer(text):
        w = m.group(0).lower()
        stem = next((s for s in stems if w.startswith(s)), None)
        if stem and stem not in seen:
            seen.add(stem)
            found.append((m.start(), m.group(0)))

    parts = []
    for i, (start, word) in enumerate(found):
        end = found[i + 1][0] if i + 1 < len(found) else len(text)
        seg = text[start:end]          # от препарата до следующего препарата
        s = word.capitalize()
        d, t = _DOSE.search(seg), _TIMES.search(seg)
        if d:
            s += f" {_num(d.group(1))} мг"
        if t:
            s += f" {t.group(1)} раз в сутки"
        parts.append(s)

    mon = ["контроль " + m.group(1).strip() for m in _MON.finditer(text)]
    return {"prescription": " + ".join(parts), "monitoring": ", ".join(mon),
            "dropped": [], "rejected": [], "tokens": 0}
