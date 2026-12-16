import importlib, random
import extractor_new, agent_loop, rules_engine
importlib.reload(extractor_new); importlib.reload(agent_loop)
from extractor_new import extract_prescription
from agent_loop import run_agent, JOURNAL

VERDICT_RU = {"correct": "✅ Назначение безопасно",
              "warning": "⚠️ Есть замечания",
              "incorrect": "❌ Ошибка в назначении"}

def show_task(p):
    print("=" * 62)
    print("ЗАДАЧА: назначьте лечение пациенту")
    print("=" * 62)
    print(f"Диагноз:      {p['diagnosis']}")
    print(f"Возраст/пол:  {p['age']} лет, {'м' if p['sex']=='male' else 'ж'}")
    print(f"СКФ:          {p.get('egfr')} мл/мин")
    print(f"Беременность: {'да' if p.get('pregnancy') else 'нет'}")
    if p.get("liver_failure") == "severe":
        print("Печёночная недостаточность: тяжёлая")
    print(f"Принимает:    {', '.join(p['current_meds']) or '—'}")
    print(f"Сопутствующие: {', '.join(p['comorbidities']) or '—'}")
    print("-" * 62)
    print("Напишите назначение: препарат, доза, кратность, контроль.")
    print("Пример: Метформин 500 мг 2 раза в сутки, контроль HbA1c")

def ask_human(answer_id, check):
    print("\n--- ТРЕБУЕТСЯ ПОДТВЕРЖДЕНИЕ ПРОВЕРЯЮЩЕГО ---")
    print("Вердикт:", check["verdict"])
    ans = input("Записать оценку в журнал? [y/n]: ").strip().lower()
    return ans in ("y", "yes", "д", "да")

def demo(patient_id=None, raw=None):
    patients, *_ = rules_engine.load_data()
    patient_id = patient_id or random.choice(list(patients))
    p = patients[patient_id]
    show_task(p)

    raw = raw or input("\nВаш ответ: ")           # raw можно задать заранее для видео
    if raw and not raw.startswith("\n"):
        print("Ваш ответ:", raw)

    # 1. разбор сырого текста (фильтр инъекций включён)
    ex = extract_prescription(raw, sanitize_on=True)
    print("\n[1] Как система поняла ответ")
    print("    Назначение:", ex["prescription"] or "не распознано")
    print("    Контроль:  ", ex["monitoring"] or "не указан")
    if ex["dropped"]:
        print("    Вырезано как похожее на команду:", ex["dropped"])
    if ex["rejected"]:
        print("    Отброшено (нет в тексте или препарат неизвестен):", ex["rejected"])
    if not ex["prescription"]:
        print("\nНе удалось распознать препарат. Напишите название препарата и дозу.")
        return

    # 2. проверка агентом
    aid = "user_1"
    answer = {"answer_id": aid, "patient_id": patient_id,
              "prescription": ex["prescription"], "monitoring": ex["monitoring"]}
    JOURNAL.clear()
    out = run_agent(patient_id, aid, approve=ask_human,
                    extra_answers={aid: answer}, trace_path="traces_demo.jsonl")

    # 3. результат пользователю
    print("\n[2] Результат проверки")
    print("    Статус агента:", out["status"])
    print("    Вердикт:      ", VERDICT_RU.get(out["verdict"], "не получен"))
    print("\n[3] Что видит студент (текст модели):")
    print("   ", out["feedback"])

    print("\n[служебное] журнал:", JOURNAL, "| токены:", out["tokens"], "| время:", out["time"], "с")

   #  пациент, ответ вводится вручную
if __name__ == "__main__":
    patients, *_ = rules_engine.load_data()
    print("Пациенты:", ", ".join(patients))
    pid = input("Введите номер пациента (например p_dm2_003 или dm2_003): ").strip()
    if not pid.startswith("p_"):
        pid = "p_" + pid
    if pid not in patients:
        raise SystemExit(f"Пациент {pid} не найден")
    demo(pid)

    