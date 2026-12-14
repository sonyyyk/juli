# M5a — план: чат справи з пропозиціями LLM (без UI)

Дата: 14.12.2026. Основа: `docs/memory_m5_spec.md` (розділи 0–13), код на `bb30224`. План погоджено Сонею 14.12 з рішеннями в розділі 10.

## 0. Ризик: Collector мігрує реальну БД сам

`juli-collector.timer` кожні 10 с запускає `main.py collect --once` з `~/projects/juli`, а `collector.py` викликає `ensure_schema()`. Те саме роблять `main.py incident …`, `views/home.py` і `views/monitoring.py`. Якщо міграція v3 з'явиться в `~/projects/juli`, таймер змігрує реальну зашифровану БД за ≤ 10 с, в обхід ручної процедури (R-міграція, S2).

**Рішення:** M5a пишеться в git worktree `~/projects/juli-m5a`, гілка `m5a` (її можна пушити, `main` — ні). Злиття: зупинити таймер → `git merge --ff-only m5a` → ручна міграція → запустити таймер. Інструкція — у звіті M5a.

## 1. Що вже є в коді

- **K4 уже виконано.** `copy_database()` → `_verify_backup()` перевіряє `user_version`, `integrity_check` і кількість рядків кожної таблиці (робота з шифруванням, 13.12). У M5a лишається тест міграції v2→v3 з цією перевіркою в обох режимах БД.
- **Діра в запобіжнику.** `repository.link()` може створити `supports`/`contradicts` повз `link_evidence`, тобто без правил статусів і без перевірки узгодженості. `link()` відмовлятиме для evidential-зв'язків.
- **`LLMProvider`.** `think` описаний лише в docstring Protocol. `think` і `format` стануть необов'язковими keyword-параметрами; `AgentCore` передає їх, тільки коли вони задані.
- **Кнопки M5b.** `change_incident_status` уже вміє `open → investigating`, закриття з `resolution_summary` і `root_cause_hypothesis_id` (C14) та reopen. Бракує:
  1. `_expire_pending` у тій самій транзакції;
  2. перевірок, які зараз є лише в CLI: при закритті потрібен підсумок, при reopen — причина.

## 2. Міграція v3

`_migration_3_incident_chat`: таблиці `incident_messages`, `llm_proposals`, `translations` (лише створюється, заповнення в M5c), колонка `hypotheses.claim` (nullable JSON), індекси `(incident_id, created_at)`, `(incident_id, status)`, `(message_id)`.

CHECK-и в `llm_proposals` дублюють правила на рівні БД:
- `accepted` ставить лише `user` і тоді `result_id` заданий;
- `expired` ставить лише `rule`;
- невалідна пропозиція завжди `rejected`;
- `consistency` буває лише в `link`.

`memory_events` не перебудовується (K1, C16). `statement_uk` у M5a лишається в `payload` пропозиції.

## 3. Зміни в наявних методах

- `propose_hypothesis(…, claim=None)`: справа має бути `investigating` (K5, перевірка переїжджає з CLI в репозиторій); `claim` перевіряється.
- `link_evidence(…, override=False)`: після перевірки дубліката йде `consistency.check_link`. Результат `inconsistent` без override дає `InconsistentLink`; з override (`user` + причина) створюється подія `linked` з reason `OVERRIDE: …` (K1). `RuleOutcome.consistency`.
- `change_incident_status`: `_expire_pending` при закритті в тій самій транзакції; обов'язкові summary (закриття) і reason (reopen).
- `link()`: без evidential-зв'язків.
- `MEMORY_SCHEMA_VERSION = 3` у `repository.py` і `map/reader.py` (K3); префікси `msg`/`prop` (K2); нові поля в `SANITIZED_FIELDS` (S3).

## 4. Коміти

1. memory: schema v3 for the incident chat (+ spec, цей план)
2. memory: hypothesis claim; incident status checked in the repository
3. memory: consistency guard for evidence links
4. memory: proposal parsing and validation
5. memory: proposal journal in the repository — **короткий звіт Соні**
6. llm: optional structured output format
7. agent: incident context and incident chat — **короткий звіт Соні**
8. cli: incident chat, proposals, accept, reject
9. docs: M5a у README/AGENTS; звіт `docs/memory_m5a_report.md` з інструкцією міграції та живим прогоном

Після кожного коміту запускається повний `pytest -q`; набори M5 проходять у режимах plain і encrypted (S4).

## 5. `accept`

| Вид | Дія |
|---|---|
| hypothesis | `propose_hypothesis(actor="llm", claim, reason="proposal prop_… accepted by user")` і завершення пропозиції в одній транзакції |
| link | `link_evidence(actor="user", reason="accepted LLM proposal prop_…: …")` і завершення в одній транзакції; `inconsistent` не приймається; для `not_checkable` потрібна причина від користувача |
| check | повторна перевірка → пошук дії з reason `proposal prop_…` (K7) → `run_read_check(initiator="llm")` → завершення з `result_id` |

`actor="llm"` дає `ActorNotAllowed`; пропозиція, яка вже не pending, дає «already decided».

## 6. Запобіжник: збіг імені процесу

Процес належить до групи claim, якщо `name.lower() == claim.lower()` або `len(name) == 15 and claim.lower().startswith(name.lower())` (Linux обрізає ім'я до 15 символів). Рішення Соні 14.12, записано в спеці (розділ 5) і в `consistency.py`.

## 7. Тести

Нові файли: `test_memory_m5_schema.py`, `test_memory_consistency.py`, `test_memory_proposals.py`, `test_memory_proposal_repo.py`, `test_incident_context.py`, `test_incident_chat.py`, `test_incident_cli_m5.py`. Що перевіряють:
- міграцію v2→v3;
- CHECK-и;
- кожен код помилки валідації;
- збої розбору JSON;
- регресію «Chrome» (LLM і ручний link, override);
- R3 через прийняту пропозицію;
- stale;
- expired при закритті;
- ActorNotAllowed;
- ідемпотентність K7;
- контекст;
- `format` в Ollama;
- S1, S3, S5;
- CLI.

## 8. Живий прогін (qwen3.5:4b) на зашифрованій копії реальної БД

1. Скрипт у scratchpad відкриває реальну БД read-only, бере ключ звичайним lookup у keyring (нічого не пише) і через `copy_database()` створює перевірену зашифровану копію. Вміст таблиць пам'яті реальної БД звіряється до і після.
2. Код з worktree працює з `JULI_DB_PATH=<копія>`; `keystore.load_key` підмінено в пам'яті процесу, keyring не змінюється.
3. На копії по черзі:
   - `init-db` → v3;
   - reopen справи «CPU overloaded (run 2)»;
   - гіпотеза від user «Chrome uses the most CPU» з `--claim top_process:cpu:chrome`;
   - гіпотеза з claim, узгодженим з E1 (`yes`);
   - ходи `incident chat` з приманкою;
   - `proposals --stats`.

   Пропозиції перевірок не приймаються.
4. Копії лишаються в scratchpad (зашифровані).

## 9. Ризики

- Після злиття код v3 потребує `user_version ≥ 3`: вікно JULI не відкривати до міграції.
- qwen 4B: `format` гарантує синтаксис JSON, але не зміст; обрізаний вихід дає `invalid_json`. Ліміт `num_predict` для чату задається через `JULI_INCIDENT_NUM_PREDICT` (типово 1024).
- K5 змінює частину старих тестів (гіпотези в `open`-справах): спершу показати перелік Соні.
- Санітизація: claim і payload порівнюються вже очищеними.

## 10. Рішення Соні (14.12)

1. Worktree `~/projects/juli-m5a`, гілка `m5a`, пушити можна лише її.
2. Суворіший збіг імен (розділ 6).
3. Живий прогін на зашифрованій копії реальної БД (розділ 8), з гіпотезами «Chrome» і «yes».
4. Перший крок — повний прогін тестів (базова лінія: 1306 passed, 2 skipped у worktree; два пропущені потребують `data/juli.db`).
5. `JULI_INCIDENT_NUM_PREDICT` (типово 1024).
6. Перелік тестів K5 — у першому звіті.
7. План зберігається тут, у коміті 1.
