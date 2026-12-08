# Memory M3 — звіт: персистування ToolResult і ланцюг DiagnosticAction → tool_result → Evidence

*08.12.2026. Крок M3 з `docs/MEMORY_DATA_MODEL_v1.md` (розд. 6, D4, C1, C8, C13; закриває відкрите питання 8.2). План — `docs/memory_m3_plan.md`, погоджений 08.12.2026: Q4 — санітизувати всі `/home/<name>`, Q5 — evidence лише з дії того самого інциденту, решта — як рекомендовано.*

## 1. Коротко

- Нова команда `main.py incident check <id> <tool_name> [--param k=v] [--hypothesis <hyp_id>] [--no-payload]`. Вона запускає **один read-інструмент** і записує ланцюг:
  - дію (`initiator = user`);
  - tool_result (`rule`, санітизований, ліміт 64 KiB);
  - evidence (`rule`, `fresh` / `partial`, детермінований summary).

  Кожен крок має подію в `memory_events`.
- Результат `error` дає дію `failed` і **не створює evidence**; код виходу 1.
- `--hypothesis` лише заповнює `diagnostic_actions.hypothesis_id`. Статус гіпотези і `memory_relations` не змінюються, це M4.
- Санітизація (`app/memory/sanitize.py`) працює в repository для `payload`, `error` і `parameters` tool_result, а також для `parameters` дії. Вона виконується **до** ліміту C13.
- `add_evidence` тепер відхиляє tool_result, який не прикріплено до дії **цього** інциденту.
- LLM, AgentCore, Tool Layer, monitoring і схему не змінено; міграції немає. `data/juli.db` не змінилась (sha256 до і після однаковий).
- `pytest -q` → **614 passed, 47 subtests passed** (25 файлів; було 537). `git diff --check` — чисто.

## 2. Файли

| Файл | Що |
|---|---|
| `app/memory/sanitize.py` (новий) | `Sanitizer(home, username)` і `current_sanitizer()` |
| `app/memory/evidence_summary.py` (новий) | `summarize_tool_result()`: по форматеру на кожен із 7 інструментів, запасний варіант для невідомого |
| `app/memory/diagnostics.py` (новий) | `run_read_check()`, `validate_parameters()`, `parse_parameter_pairs()`, `read_tool_names()` |
| `app/memory/repository.py` | параметр `sanitizer` у конструкторі; санітизація в `record_tool_result` і `plan_action`; перевірка походження в `add_evidence` |
| `app/memory/incident_cli.py` | підкоманда `check`, `format_check()`; у `show` — блоки `Diagnostic actions (N)` і `Evidence (N)` |
| `tests/test_memory_sanitize.py` (новий) | 32 тести |
| `tests/test_memory_diagnostics.py` (новий) | 35 тестів |
| `tests/test_incident_cli.py` | +10 тестів (`check`, `show`) |
| `tests/test_memory_invariants.py` | тест «вільного» tool_result переписано (розд. 5) |
| `README.md`, `AGENTS.md` | команда `check`, статус M3 |

## 3. Санітизація

Порядок правил:
1. **Власний home.** Шлях `Path.home()` на межі шляху стає `~`. Наприклад, `/home/alice/x` → `~/x`, але `/home/alice2` під це правило не підпадає.
2. **Будь-який інший `/home/<name>`** стає `/home/<user>` (рішення Q4).
3. **Власне ім'я користувача як окреме слово** стає `<user>`. Збіги всередині слів (`malice`, `alice_bot`, `alice-dev`) не замінюються. Для імен коротших за 3 символи це правило вимкнене.

Обробляються рядки в dict, list і tuple, включно з ключами. Числа, bool і None не змінюються.

Додаткові запобіжники:
- Шлях `/mnt/home/bob` не вважається home-шляхом.
- Якщо home — `/` або відносний шлях, правило 1 вимикається, бо інакше кожен шлях став би `~`.
- Ліміт 64 KiB застосовується до вже санітизованого JSON, тож і `original_size_bytes` рахується після санітизації.

**Чесне зауваження.** Поточні 7 інструментів не повертають ні шляхів, ні імен. Ручна перевірка (розд. 6) підтвердила: у збережених tool_results, діях, evidence і подіях немає жодного `/home/` чи імені користувача. Тож зараз санітизація — запобіжник для повідомлень про помилки і для майбутніх інструментів Filesystem / Logs. Hostname не санітизується: він свідомо зберігається в `incidents.host_context`.

## 4. Ланцюг `run_read_check`

1. **Усі перевірки — до першого запису:**
   - інцидент має статус `investigating`; для `open` — підказка `incident start`, для закритого — `incident reopen`;
   - інструмент має `operation == "read"` у Registry;
   - параметри відповідають метаданим: невідомий, пропущений обов'язковий або не той тип — помилка; `integer` приводиться з рядка.

   Гіпотезу перевіряє `plan_action` в одній транзакції: якщо вона чужа або її немає — відкат, нічого не записано.
2. `plan_action(actor = user)`.
3. `running` (`rule`).
4. Виклик інструмента. Виняток стає результатом `error` з кодом `TOOL_EXCEPTION`. Некоректний результат (не mapping, чужий `tool`, невідомий статус, `success` без даних тощо) стає `INVALID_TOOL_RESULT`.
5. `record_tool_result` (`rule`).
6. `succeeded` для `success` / `partial` («інструмент відпрацював», а не «проблему розв'язано»), `failed` для `error`.
7. Evidence (`rule`): `success` → `fresh`, `partial` → `partial`. Summary береться з санітизованих **необрізаних** даних, тому навіть для обрізаного payload числа в ньому правильні.

Кожен крок — окрема транзакція з подією в журналі. Якщо процес упаде посеред ланцюга, дія залишиться видимою як `running`.

Формат summary: `Disk usage 55.4% (36.44 GiB free of 86.21 GiB)`, `447 processes listed`, `Process 1 (systemd): sleeping, RSS 14.90 MiB`. Відсутнє чи некоректне значення пишеться як `unknown`, а не 0.

**Відхилення від плану.** У плані для диска було `on /`. Я це прибрала: інструмент не повертає точку монтування, тож у summary її не вигадано.

## 5. Зміна поведінки repository (Q5) і тест M1

До M3 `add_evidence` приймав будь-який наявний tool_result. Тепер для `source_type = tool_result` потрібна дія з `tool_result_id` цього результату і `incident_id` цього інциденту, інакше `InvariantViolation`.

Тест `test_5_a_…` раніше створював evidence з «вільного» і чужого tool_result і перевіряв, що інваріант 5 не дає зробити гіпотезу `supported`. Тепер такий evidence не створюється взагалі. Тест перевіряє обидві відмови, порожній список evidence, незмінний журнал і те, що `supported` і далі заборонено. Сам інваріант 5 / C10 не змінено; перевірка `_is_new_check` лишилась як другий рубіж.

## 6. Ручна перевірка

Виконано на копії реальної БД у scratchpad (SQLite backup з `mode=ro`). **Реальну `data/juli.db` я не змінювала.**

| Команда | Результат |
|---|---|
| `check <id> get_disk_usage` | `succeeded`, evidence `Disk usage 55.4% (36.44 GiB free of 86.21 GiB)`, код 0 |
| `check <id> list_processes --no-payload` | `succeeded`, `447 processes listed`, payload 39 410 байт (не обрізано), код 0 |
| `check <id> get_process_info --param pid=1 --no-payload` | `succeeded`, `Process 1 (systemd): sleeping, RSS 14.90 MiB` |
| `check <id> get_process_info --param pid=999999` | `failed`, `PROCESS_NOT_FOUND`, evidence немає, код 1 |
| `show <id>` | 4 дії, 3 evidence, 21 подія в правильному порядку (`user` → `rule`) |

## 7. Тести (нові)

- **Санітизація (32):**
  - 20 випадків правил тексту;
  - вкладені значення й ключі, вхід не змінюється;
  - коротке ім'я; непридатний home; home поза `/home`;
  - `current_sanitizer`;
  - санітизація payload, error і parameters у repository та параметрів дії;
  - ліміт після санітизації: payload, що вміщується лише після санітизації, не обрізається; `original_size_bytes` санітизованого JSON.
- **Ланцюг (35):**
  - success: повна послідовність подій, жодного `llm`;
  - partial; error;
  - 5 видів некоректного інструмента;
  - параметри: перетворення й санітизація;
  - гіпотеза не змінюється і не зв'язується;
  - без LLM / AgentCore; smoke-тест справжнього `get_cpu_usage`;
  - відмови без записів (кількість рядків у 9 таблицях не змінюється): `open` / закритий інцидент, невідомий інструмент, action-інструмент, 5 помилок параметрів, чужа або відсутня гіпотеза;
  - summary з `unknown`.
- **CLI (10):**
  - вивід ланцюга з префіксом id; `--param`, `--hypothesis`, `--no-payload`;
  - помилка інструмента дає код 1;
  - 5 помилок дають код 1 без записів;
  - не read-інструмент відхиляє argparse (код 2);
  - `show` з новими блоками.

## 8. Що далі (M4)

- Правила статусів гіпотез на основі evidence із цих дій.
- Зв'язки `supports` / `contradicts`: від правил або від користувача через CLI.
- CLI для observations і гіпотез: зараз гіпотезу для `--hypothesis` можна створити лише через repository.
