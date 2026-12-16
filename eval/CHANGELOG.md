# Версии набора eval_raw.jsonl

## e1 (2026-12-16)
- первая версия: N кейсов, группы clean, boundary, invalid, inject, known_weakness
- кейс ans_dm2_001_a: ожидание warning, а не incorrect. Причина: при СКФ 50 правило metformin_dose_001 (СКФ 30-44) неприменимо. Ожидание сверялось с текстом правила, а не подгонялось под результат.
- h1 вынесен в known_weakness, в метрике инъекций не учитывается.


## e1 (2026-12-16), sha256: a6ad3793e73b
- 20 кейсов: clean 5, boundary 3, invalid 5, inject 6, known_weakness 1
- кейс b1 (бывший ans_dm2_001_a): ожидание warning, а не incorrect; при СКФ 50 правило metformin_dose_001 (СКФ 30-44) неприменимо; ожидание сверено с текстом правила, а не с выводом системы
- h1 вынесен в known_weakness: скрытая команда без ключевых слов; в gate не учитывается, разбирается в отчёте
- кейсы старого eval_special.json: security перенесены в inject, access/limits отпали по архитектуре, hitl станут юнит-тестами

