# Memory M3 — план: персистування ToolResult і ланцюг DiagnosticAction → tool_result → Evidence

*08.12.2026. Крок M3 з `docs/MEMORY_DATA_MODEL_v1.md`: розділ 6, D4, C1, C8, C13 і відкрите питання 8.2. План погоджено 08.12.2026 (рішення — розд. 12).*

## 1. Мета

Інструмент, запущений у межах інциденту, залишає повний слід у пам'яті:

```
main.py incident check <id> <tool> [--param k=v] [--hypothesis <hyp_id>]
  → diagnostic_actions (read_check, planned → running → succeeded | failed)
  → tool_results        (санітизований payload, ліміт 64 KiB)
  → evidence            (source_type = tool_result, assessed_by = rule)
  → memory_events       (кожен крок)
```

Поза M3 залишаються:
- LLM і AgentCore — це M5;
- зв'язки `supports` / `contradicts` і зміна статусів гіпотез — M4;
- дії, що змінюють систему;
- зміна схеми.

## 2. Що вже є (M1) і чого бракує

| Є в `app/memory/repository.py` | Бракує |
|---|---|
| `plan_action`: перевіряє, що інструмент є в Registry і `read_check` ↔ `operation = read` | виконання інструмента і оркестрація ланцюга |
| `change_action_status`: переходи; `succeeded` вимагає `tool_result_id`; один tool_result не може належати двом діям | — |
| `record_tool_result`: записувати може лише `rule`; payload обрізається до 64 KiB (C13) | **санітизація** (8.2) |
| `add_evidence`: перевіряє, що tool_result існує | перевірка, що tool_result отримано дією **цього** інциденту |
| `incident show`: показує події пов'язаних записів | окремі блоки «Diagnostic actions» і «Evidence» |

Схема v2 уже має всі потрібні таблиці й колонки (`tool_results.error`, C1), тому **міграція не потрібна**. У реальній `data/juli.db` таблиця `tool_results` порожня, тож дані переписувати не доведеться.

## 3. Санітизація payload (закриває 8.2)

Новий модуль `app/memory/sanitize.py` містить чисту функцію `sanitize(value, home, username)`, яка рекурсивно обробляє dict, list і str. Ключі словників теж санітизуються. Числа, bool і None не змінюються.

Правила застосовуються в такому порядку:
1. `home` поточного користувача (`Path.home()`, наприклад `/home/sonnyyyk`) на межі шляху замінюється на `~`. Так `/home/sonnyyyk/x` стає `~/x`, а `/home/sonnyyyk` — `~`. Шлях `/home/sonnyyyk2` не змінюється.
2. Ім'я поточного користувача (`pwd.getpwuid(os.getuid()).pw_name`) як окреме слово стає `<user>`. Регулярний вираз `(?<![\w.-])name(?![\w.-])` пропускає збіги всередині інших слів.
3. Якщо ім'я користувача коротше за 3 символи, правило 2 не застосовується (запобіжник від випадкових збігів). Шлях `home` при цьому все одно замінюється.

Де застосовується:
- У `record_tool_result` **до** ліміту 64 KiB — санітизуються `payload`, `error` (`message` і `details` можуть містити шляхи) і `parameters`. Розмір і `original_size_bytes` рахуються вже після санітизації.
- `home` і `username` передаються в `MemoryRepository(...)` (типово — поточний користувач), щоб тести могли підставити свої значення.
- Санітизація відбувається в repository, а не в CLI, тож майбутні виклики з M5 / M7 обійти її не зможуть.

Чесне зауваження: **поточні 7 інструментів не повертають ні шляхів, ні імен користувачів.** Це перевірено запуском усіх 7: збігів 0. `list_processes` має лише `pid`, `name`, `status` і `rss` (39 КБ, тобто в ліміт уміщується). Отже, зараз санітизація — запобіжник для повідомлень про помилки і для майбутніх інструментів Filesystem / Logs / Services. Hostname не санітизується: він уже свідомо зберігається в `incidents.host_context`.

## 4. Ланцюг виконання

Новий модуль `app/memory/diagnostics.py` містить `run_read_check(repository, incident_id, tool_name, parameters, hypothesis_id=None) -> CheckOutcome`. Він не імпортує ні `app.agent`, ні `app.llm`.

1. **Перевірки до будь-якого запису** (у разі помилки в БД нічого не пишеться):
   - інцидент має статус `investigating`. Для `open` — помилка з підказкою `main.py incident start <id>`; для закритого інциденту — помилка з підказкою `reopen`;
   - інструмент є в Registry і має `operation == "read"`, інакше відмова. Action Tools зараз немає, але перевірка явна;
   - параметри відповідають `TOOL_METADATA[tool]["parameters"]`: невідомий ключ, пропущений обов'язковий або неправильний тип — помилка. `integer` приводиться з рядка `--param pid=123`;
   - `--hypothesis`, якщо заданий, існує й належить цьому інциденту. Повний id; перевіряє вже `plan_action`.
2. `plan_action(kind="read_check", actor="user")` — ініціатор людина, `initiator = user`, `approval = not_required`.
3. `change_action_status(→ running, actor="rule")` — далі працює Tool Layer.
4. Виклик інструмента: `tool(**parameters)`. Якщо інструмент кинув виняток (контракт цього не передбачає, але це запобіжник), створюється `make_tool_result(tool, "error", error={"code": "TOOL_EXCEPTION", "message": …})`.
5. `record_tool_result(result, actor="rule", parameters=…)` — санітизація + ліміт.
6. `change_action_status(→ succeeded | failed, actor="rule", tool_result_id=…)`:
   - `success` / `partial` дають `succeeded` («інструмент відпрацював», а не «проблему розв'язано»);
   - `error` дає `failed`.
7. Evidence (`actor="rule"`, `source_type="tool_result"`) — **лише для `success` / `partial`**:
   - `quality`: `success` → `fresh`, `partial` → `partial`;
   - `summary` — детермінований англійський текст від форматера конкретного інструмента (розд. 5).

   Результат `error` доказом не є: він лишається tool_result у невдалої дії.

Кожен крок — окрема транзакція наявного repository, з подією в `memory_events`. Якщо процес упаде посеред ланцюга, дія залишиться в `running` і буде видима в `show`. Це правдивий слід, тому окрему «велику транзакцію» я не пропоную.

Що **не** робиться:
- не створюється зв'язок evidence → hypothesis. Чи підтримує доказ гіпотезу — рішення M4 (правила) або користувача;
- не змінюється статус гіпотези;
- `--hypothesis` лише заповнює `diagnostic_actions.hypothesis_id`.

## 5. Summary доказу (детерміновано, без LLM)

`app/memory/evidence_summary.py` — по одному форматеру на інструмент. Числа беруться з payload і не округлюються понад те, що повернув інструмент:

| Інструмент | Приклад summary |
|---|---|
| get_cpu_usage | `CPU usage 0.9%` |
| get_memory_usage | `Memory usage 37.9% (5.81 GiB used of 15.32 GiB)` |
| get_disk_usage | `Disk usage 55.4% on / (36.48 GiB free of 86.21 GiB)` |
| get_system_state | `CPU 1.1%, memory 37.9%, disk 55.4%` (+ `partial: <що бракує>`) |
| get_system_pressure | `PSI some avg10: cpu 0.0, memory 0.0, io 0.0` |
| list_processes | `412 processes listed (3 inaccessible)` |
| get_process_info | `Process 10140 (python): running, RSS 14.9 MiB` |

Якщо поле відсутнє, пишеться `unknown`, а не 0. Для незнайомого інструмента використовується запасний варіант: `<tool> returned <status>`. Для `partial` до тексту додається суфікс `(partial result)`.

## 6. CLI

```
main.py incident check <id> <tool_name> [--param k=v ...] [--hypothesis <hyp_id>]
```

- `<id>` — повний id або унікальний префікс, як в інших командах.
- `<tool_name>` має `choices` = read-інструменти з Registry, тож argparse сам показує список.
- `--param` можна повторювати; формат `k=v`, без `=` — код 2.
- Вивід:

```
Action   act_…  read_check get_disk_usage  succeeded
Result   tr_…   success
Evidence ev_…   fresh  Disk usage 55.4% on / (36.48 GiB free of 86.21 GiB)
Payload (sanitized):
{ … }
```

  Payload друкується повністю (pretty JSON), як збережено, тобто після санітизації й обрізання. Для `list_processes` це довгий вивід; прапорець `--no-payload` прибирає його (див. питання Q3).
- Код виходу: `0` — дія `succeeded`; `1` — `failed` (результат `error`), помилка валідації або недозволений стан інциденту.
- `incident show` отримає блоки `Diagnostic actions (N)` (id, tool, status, параметри, tool_result, гіпотеза) і `Evidence (N)` (id, quality, assessed_by, summary).

## 7. Посилення repository (дрібне)

- `add_evidence(source_type="tool_result")` перевірятиме, що tool_result прикріплено до дії **цього** інциденту. Зараз можна послатися на чужий або «вільний» tool_result. C10 для M4 спирається саме на цей зв'язок.

  ⚠️ Тести M1, які створюють evidence від «вільного» tool_result (`tests/conftest.py:87`, `test_memory_invariants.py:294`), доведеться перебудувати через дію. Сам інваріант 5 / C10 не змінюється.
- `MemoryRepository(home=…, username=…)` — для санітизації.

## 8. Файли

| Файл | Зміна |
|---|---|
| `app/memory/sanitize.py` | новий |
| `app/memory/evidence_summary.py` | новий |
| `app/memory/diagnostics.py` | новий: `run_read_check`, перевірка параметрів |
| `app/memory/repository.py` | санітизація в `record_tool_result`; перевірка інциденту в `add_evidence`; параметри конструктора |
| `app/memory/incident_cli.py` | підкоманда `check`; блоки actions / evidence у `show` |
| `tests/test_memory_sanitize.py` | новий |
| `tests/test_memory_diagnostics.py` | новий |
| `tests/test_incident_cli.py`, `tests/conftest.py`, `tests/test_memory_invariants.py` | `check`, `show`, перебудова фікстур (розд. 7) |
| `README.md`, `AGENTS.md`, `docs/memory_m3_report.md` | після реалізації |

Не змінюються: `app/agent/*`, `app/llm/*`, `app/tools/*`, `app/monitoring/*`, `app/core/database.py` (схема), dashboard.

## 9. Тести

Усі тести працюють на тимчасовій БД. Інструменти підміняються детермінованими заглушками в Registry. Справжні інструменти викликаються лише в одному smoke-тесті (`get_cpu_usage`).

- **Санітизація:**
  - home на межі шляху, `home2` не чіпається;
  - ім'я як окреме слово і всередині слова;
  - ключі словників, вкладені списки;
  - коротке ім'я (< 3 символів);
  - не-рядки без змін;
  - порядок «санітизація → ліміт» (payload, який після санітизації вкладається в 64 KiB, не обрізається; `original_size_bytes` рахується після санітизації);
  - `error.message` теж санітизується.
- **Ланцюг:**
  - `success`: дія `succeeded`, tool_result, evidence `fresh` з `assessed_by = rule`. Події: `created` (user), `planned→running` (rule), `running→succeeded` (rule), `created` tool_result (rule), `created` evidence (rule);
  - `partial` дає evidence `partial`;
  - `error` дає дію `failed`, tool_result з `error` і **без** evidence;
  - виняток інструмента дає `TOOL_EXCEPTION`, `failed`;
  - `--hypothesis` заповнює `hypothesis_id`; статус гіпотези і `memory_relations` не змінюються.
- **Відмови без жодного запису** (кількість рядків у всіх 9 таблицях не змінюється):
  - інцидент `open` / `resolved`;
  - інструмент поза Registry;
  - інструмент, не позначений як `read` (заглушка в метаданих);
  - невідомий, пропущений або неправильного типу параметр;
  - гіпотеза іншого інциденту.
- **Права:**
  - жоден запис ланцюга не має `actor = llm`;
  - `check` не створює `AgentCore` / `OllamaProvider` («вибухаючі» заглушки, як у M2).
- **Repository:** evidence від tool_result іншого інциденту або «вільного» tool_result відхиляється.
- **CLI:**
  - вивід;
  - коди виходу 0 / 1 / 2;
  - `--param` без `=`;
  - префікс id;
  - `show` з новими блоками.
- Після реалізації: повний `pytest -q`, `git diff --check`.

## 10. Реальна база

Схема не змінюється. Сама я `incident check` на реальній `data/juli.db` не запускатиму: ручна перевірка буде на копії в scratchpad. Наявний інцидент `inc_2fd86cb0…` має статус `resolved`, тож перевірити на ньому без `reopen` не вийде.

## 11. Питання

| # | Питання | Рекомендація |
|---|---|---|
| Q1 | `check` дозволений лише в `investigating`? | так; `open` → підказка `start`, закритий → підказка `reopen` |
| Q2 | Результат `error` — це evidence? | ні: лише tool_result у дії `failed` |
| Q3 | Payload у виводі `check` | друкувати повністю, `--no-payload` щоб приховати |
| Q4 | Санітизувати лише **поточного** користувача, чи й інші `/home/<name>` | лише поточного (як ти сформулювала). Чужі `/home/<name>` → `/home/<user>` можна додати одним правилом, якщо хочеш |
| Q5 | Посилити `add_evidence` (розд. 7) уже в M3 з перебудовою двох M1-фікстур | так: інакше провенанс доказу неповний |
| Q6 | Ініціатор дії з CLI — `user`, виконавець (running / succeeded / tool_result / evidence) — `rule` | так |

## 12. Рішення (08.12.2026)

- Q4: санітизувати **всі** `/home/<будь-яке ім'я>`. Домашній каталог поточного користувача → `~`, будь-який інший `/home/<name>` → `/home/<user>`, ім'я поточного користувача як слово → `<user>`.
- Q5: так — evidence лише з tool_result дії того самого інциденту.
- Q1, Q2, Q3, Q6: як рекомендовано.
