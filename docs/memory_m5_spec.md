# JULI — M5: чат справи з пропозиціями LLM (специфікація, 13.12.2026)

Статус: **чернетка на погодження Соні**. Звірено з репозиторієм на коміті `5b15f74`.
Основа: `MEMORY_DATA_MODEL_v1.md` (D6, C7, C8, інв. 3–5), `Case_study_002_cpu_2026-12-08.md` (знахідка «Chrome»).

## 0. Мета й межі

**Мета.** У справі (Incident Chat, D6) LLM розмовляє з користувачем і **пропонує** три види записів: гіпотезу, перевірку (read check) і зв'язок доказу з гіпотезою. Кожна пропозиція проходить детерміновану перевірку. Записом у пам'яті вона стає лише після рішення користувача. Усі пропозиції, навіть відхилені й непридатні, зберігаються в журналі `llm_proposals`. Це дані для диплому: скільки пропозицій були придатні, скільки прийнято, скільки помилок спіймав запобіжник.

**Що вже є в коді й не змінюється:**
- `link_evidence(actor="llm")` уже заборонено: LLM-зв'язок не може запустити правила статусів;
- `decide()` (R1a–R4) і `run_read_check()` використовуються як є;
- General Chat (`AgentCore`, вкладка «Розмова») лишається без пам'яті (D6).

**Поза M5:** консолідація (M6), retrieval (M7), Action Tools, автоматичне відкриття справ, embeddings.

## 1. Принципи M5

1. **LLM пропонує, код перевіряє, людина вирішує.** LLM нічого не пише в пам'ять сама. Пише код, коли користувач приймає пропозицію.
2. **Запобіжник «Chrome».** Якщо зв'язок доказ→гіпотеза можна перевірити детерміновано, його перевіряє правило. Якщо зв'язок суперечить доказу, його не можна прийняти звичайною кнопкою. Ці правила діють і для зв'язків, які створює сам користувач (`incident link`), бо в Case 002 помилилася людина.
3. **Кожна пропозиція має слід.** Повідомлення, з якого вона з'явилась, модель, результат валідації, рішення, хто вирішив і чому, id створеного запису.
4. **Англійська канонічна.** `statement` пишеться англійською (C12). Український текст потрібен лише для показу, позначається як машинний переклад і ніколи не потрапляє в правила.

## 2. Схема: міграція v2 → v3

Міграція `_migration_3_incident_chat` через наявний `ensure_schema()`. Резервна копія створюється автоматично (C5). Після міграції перевірити копію за вмістом: `user_version = 2`, `integrity_check = ok`, кількість рядків у 9 таблицях.

### 2.1. `incident_messages`: повідомлення чату справи

| Поле | Тип | Опис |
|---|---|---|
| id | TEXT PK | `msg_<uuid>` |
| incident_id | TEXT FK | |
| role | TEXT CHECK | `user` / `assistant` |
| content | TEXT | текст, який бачить користувач (для assistant це поле `reply`) |
| model | TEXT nullable | для assistant |
| parse_status | TEXT nullable | для assistant: `ok` / `invalid_json` / `schema_error` / `llm_error` |
| usage | JSON nullable | `LLMUsage.to_dict()` + `latency_ms` |
| created_at | TEXT | |

Сирий вихід моделі не зберігається, крім випадків `parse_status ≠ ok`: тоді перші 2 KiB зберігаються в `usage.raw_preview` для аналізу збоїв.

### 2.2. `llm_proposals`: журнал пропозицій

| Поле | Тип | Опис |
|---|---|---|
| id | TEXT PK | `prop_<uuid>` |
| incident_id | TEXT FK | |
| message_id | TEXT FK | повідомлення assistant, з якого пропозиція з'явилась |
| kind | TEXT CHECK | `hypothesis` / `check` / `link` |
| payload | JSON | нормалізована пропозиція: аліаси (H1, E2) вже перетворені на id |
| rationale | TEXT nullable | пояснення LLM (будь-якою мовою, лише для показу) |
| validation | TEXT CHECK | `valid` / `invalid` / `duplicate` |
| validation_errors | JSON nullable | список кодів і повідомлень |
| consistency | TEXT CHECK nullable | лише для `link`: `consistent` / `inconsistent` / `not_checkable` |
| consistency_reason | TEXT nullable | англійською, детерміновано (напр. «'chrome' is not among top-5 CPU processes; top is 'yes' 499.6%») |
| status | TEXT CHECK | `pending` / `accepted` / `rejected` / `expired` |
| decided_by | TEXT nullable | `user` / `rule` |
| decision_reason | TEXT nullable | |
| result_type, result_id | TEXT nullable | створений запис (`hypothesis`/`hyp_…`, `diagnostic_action`/`act_…`, `memory_relation`/`rel_…`) |
| model | TEXT | |
| created_at / decided_at | TEXT | |

Індекси: `(incident_id, status)`, `(message_id)`.

**Переходи** (додати в `TRANSITIONS`): `pending → accepted | rejected | expired`.
- `accepted`: лише `user`;
- `rejected`: `user`, або `rule` для непридатних пропозицій і тих, що застаріли на момент прийняття;
- `expired`: лише `rule`, коли справу закрито.

Пропозиції з `validation ≠ valid` записуються одразу з `status = rejected`, `decided_by = rule`. Кожна зміна статусу пишеться в `memory_events` (інв. 7), `entity_type = llm_proposal`.

### 2.3. `hypotheses.claim`: структуроване твердження (нове поле, nullable JSON)

Без цього поля запобіжник не може перевіряти зміст, бо вільний текст надійно не розібрати. v1 підтримує два типи:

```json
{"type": "top_process", "resource": "cpu" | "memory", "process": "chrome"}
{"type": "resource_above", "resource": "cpu" | "memory" | "disk", "threshold": 90}
```

Валідація: `process` — це ім'я процесу (`[A-Za-z0-9._+-]{1,64}`), `threshold` від 1 до 100. LLM може додати `claim` до гіпотези. Користувач може додати його в CLI (`hypothesis add … --claim top_process:cpu:chrome`). Гіпотеза без `claim` теж допустима, але її зв'язки отримують `not_checkable`. Поле знадобиться і в M7 як основа для `symptom_signature`.

### 2.4. `translations`: переклад для показу (M5c)

`(entity_type, entity_id, field, lang)` PK, `text`, `source_hash` (sha1 англійського тексту: якщо він змінився, переклад застарів), `model`, `created_at`. Таблиця лише для показу, правила й контекст LLM її не читають.

## 3. Протокол пропозицій

### 3.1. Контекст справи для LLM (`app/agent/incident_context.py`, чиста функція)

Текст англійською, ліміт `JULI_INCIDENT_CONTEXT_MAX_CHARS` (типово 6000). У контексті використовуються **короткі аліаси замість uuid**, бо модель на 4B не скопіює uuid правильно:

```
Incident: "CPU overloaded" (investigating). Symptom: ...
Observations: O1 [metric] CPU usage 100.0% (fresh, 12:55) ...
Hypotheses:
  H1 [testing, origin user] "CPU load is caused by yes processes" claim: top_process cpu yes
  H2 [proposed, origin llm] "..."
Evidence:
  E1 (check A1 list_top_processes sort_by=cpu, 12:56) Top 5 of 496 processes by CPU ...
Links: E1 supports H1 (user, why: "...")
Read tools you may propose: get_cpu_usage(), list_top_processes(sort_by: cpu|memory, limit: 1..50), ...
```

Обрізання при перевищенні ліміту: спершу старі події, потім старі спостереження. Гіпотези, докази і зв'язки не обрізаються. Відповідність аліасів і id (`AliasMap`) повертається разом із текстом і використовується при валідації.

Додатково йде скорочений контекст моніторингу (наявний `build_monitoring_context`, ліміт 1600). Історія: останні 6 повідомлень цієї справи з `incident_messages`, а не з пам'яті процесу.

### 3.2. Вихід LLM: структурований JSON

Ollama `format` = JSON Schema (додати необов'язковий параметр `format` в `OllamaProvider.generate`; інші провайдери його ігнорують). `think=false`.

```json
{
  "reply": "коротка відповідь українською",
  "proposals": [
    {"kind": "hypothesis", "statement": "English text", "statement_uk": "український текст",
     "claim": {...} | null, "rationale": "..."},
    {"kind": "check", "tool": "list_top_processes", "parameters": {"sort_by": "cpu"},
     "hypothesis": "H2" | null, "rationale": "..."},
    {"kind": "link", "evidence": "E1", "relation": "supports" | "contradicts",
     "hypothesis": "H2", "rationale": "..."}
  ]
}
```

Не більше 3 пропозицій за хід, зайві відкидаються з кодом `too_many`. Якщо JSON не розібрався, нічого не повторюємо: показуємо текст як є (або повідомлення про помилку), пропозицій немає, а `parse_status` фіксує збій. Ця частота збоїв теж стане результатом для диплому.

### 3.3. Системний промпт справи (суть)

Ти JULI в межах однієї справи. Ти лише пропонуєш, статуси ставить код. Ніколи не кажи, що гіпотеза підтверджена, якщо цього немає в контексті. Посилайся тільки на аліаси з контексту. `statement` пиши англійською, `reply` — коротко українською. Пропонуй перевірку, яка може **розрізнити** гіпотези. Не пропонуй зв'язок, якщо доказ прямо не стосується гіпотези. Наявне правило «не розшифровувати назву JULI» зберігається.

## 4. Валідація (`app/memory/proposals.py`, чисті функції)

| Вид | Умови `valid` | Коди помилок |
|---|---|---|
| hypothesis | `statement` непорожній, без кирилиці, ≤ 200 символів; `claim` за схемою 2.3 або null; немає живої гіпотези з тим самим нормалізованим текстом (lowercase, пробіли, без крапки в кінці) | `empty`, `not_english`, `too_long`, `bad_claim`, `duplicate` |
| check | `tool` є серед `read_tool_names()`; `validate_parameters()` проходить; `hypothesis` (якщо вказано) — відомий аліас цієї справи | `unknown_tool`, `bad_parameters`, `unknown_alias` |
| link | аліаси E і H відомі; `relation` ∈ supports/contradicts; між ними ще немає живого зв'язку | `unknown_alias`, `bad_relation`, `duplicate` |
| усі | справа `investigating` (для hypothesis також `open`) | `incident_not_active` |

**Повторна перевірка при прийнятті.** Перед створенням запису валідація і перевірка узгодженості запускаються ще раз. Якщо стан змінився (з'явився такий самий зв'язок, гіпотеза зникла, справу закрито), пропозиція стає `rejected` з `decided_by = rule` і причиною `stale: …`.

## 5. Запобіжник: перевірка узгодженості (`app/memory/consistency.py`)

`check_link(claim, relation, tool_name, tool_payload) → (consistency, reason)` — чиста функція, працює зі збереженим `tool_results.payload`.

| claim | Доказ | supports узгоджений, якщо | contradicts узгоджений, якщо |
|---|---|---|---|
| `top_process` cpu/memory | `list_top_processes` з тим самим `sort_by` | група процесів з ім'ям `process` (сума за ім'ям, без урахування регістру) має найбільше значення в топі | ім'я відсутнє в топі |
| `resource_above` | `get_cpu_usage` / `get_memory_usage` / `get_disk_usage` / `get_system_state` | значення ≥ threshold | значення < threshold |

- Якщо умова для заявленого `relation` виконана → `consistent`.
- Якщо виконана умова протилежного `relation` → `inconsistent`. Приклад: «chrome supports», а chrome немає в топі.
- Будь-що інше (немає `claim`, інший інструмент, `partial`-доказ, процес у топі, але не перший) → `not_checkable`.

**Збіг імені процесу (рішення 14.12, уточнює K8).** Процес належить до групи claim, якщо `name.lower() == claim.lower()` **або** `len(name) == 15 and claim.lower().startswith(name.lower())`. Друга умова потрібна, бо Linux обрізає ім'я процесу до 15 символів. Буквальне «ім'я починається з claim» не застосовуємо: тоді claim `yes` захопив би процес `yesod`. Словника синонімів немає. Значення групи — це сума за всіма процесами групи в топі; «найбільший» означає, що сума групи більша за суму будь-якої іншої групи імен у топі.

**Що з цього випливає** (рекомендація, див. рішення Р1, Р3):

| consistency | Пропозиція LLM | Ручний `incident link` |
|---|---|---|
| consistent | «Прийняти» в один клік; причина зв'язку містить `consistency_reason` | проходить як зараз |
| not_checkable | «Прийняти» лише з поясненням користувача (`--reason` / поле в UI) | як зараз: `--reason` обов'язковий |
| inconsistent | прийняти **не можна**, лише відхилити | відмова; обійти можна тільки через `--override --reason "…"`, подія `override` у журналі |

Зв'язок, створений з прийнятої пропозиції, має `created_by = user`, бо вирішила людина. Reason має вигляд `accepted LLM proposal prop_…: <consistency_reason | user reason>`. Далі `link_evidence` запускає ті самі правила R1–R4.

## 6. Що робить прийняття кожного виду

| Вид | Дія | Записи |
|---|---|---|
| hypothesis | `propose_hypothesis(actor="llm", reason="proposal prop_… accepted by user")` + `claim` | гіпотеза `origin = llm`, `proposed`; `statement_uk` → `translations` |
| check | `run_read_check(initiator="llm", hypothesis_id=…)` **після натискання** користувача | action → tool_result → evidence; H `proposed → testing` (rule) |
| link | `link_evidence(actor="user", …)` | relation + правила статусів |

## 7. Інтерфейси

### 7.1. CLI (M5a, щоб тестувати й ставити експерименти без UI)

```
main.py incident chat <inc> "повідомлення"      # один хід: відповідь + пропозиції з номерами P1..P3
main.py incident proposals <inc> [--all] [--stats]
main.py incident accept <prop> [--reason "..."]
main.py incident reject <prop> --reason "..."
main.py incident link ... [--override]            # запобіжник для ручних зв'язків
main.py incident hypothesis add ... [--claim top_process:cpu:yes]
```

`--stats` показує: ходів, `parse_status` за видами, пропозицій за видами, частку valid / accepted / rejected, кількість `inconsistent`, медіану затримки.

### 7.2. UI: Головна → панель справи (M5b)

- Під хронологією справи з'являється чат (`st.chat_input` «Запитайте JULI про цю справу»). Історія завантажується з `incident_messages`.
- Під відповіддю JULI показуються картки пропозицій:
  - заголовок за видом: «Гіпотеза», «Перевірка», «Зв'язок»;
  - текст українською (переклад) з англійським оригіналом під ним дрібним шрифтом;
  - `rationale`;
  - значок узгодженості: ✓ «узгоджено з доказом», ? «потрібне ваше пояснення», ✗ «суперечить доказу» (золото = увага, як у палітрі);
  - кнопки «Прийняти» / «Відхилити». Для ✗ кнопки «Прийняти» немає. Для ? є поле «Чому ви згодні».
- Під час очікування показується індикатор «JULI думає…»: відповідь займає ≈ 8–10 с, це відомо з 8.2.
- Перевірки виконуються лише після кнопки. Нічого не запускається автоматично.

### 7.3. Переклад (M5c)

Гіпотези від LLM приходять уже з `statement_uk`. Для решти англійських тверджень (гіпотези з CLI, спостереження, summary доказів) у картці є кнопка «перекласти». Вона робить один виклик LLM на всі неперекладені тексти справи і кешує результат у `translations`. Позначка «машинний переклад». Справа без перекладу лишається англійською.

## 8. Модулі

| Файл | Що |
|---|---|
| `app/core/database.py` | міграція 3 |
| `app/memory/models.py` | `IncidentMessage`, `LLMProposal`, `Hypothesis.claim`, `Translation` |
| `app/memory/transitions.py` | переходи `llm_proposal`; `CREATE_ACTORS` |
| `app/memory/repository.py` | `add_message`, `record_proposals`, `accept_proposal`, `reject_proposal`, `expire_proposals` (виклик із `change_incident_status` при закритті), `list_messages`, `list_proposals`, `proposal_stats`; `link_evidence(..., override=False)` з перевіркою узгодженості |
| `app/memory/proposals.py` | парсинг JSON, аліаси, валідація |
| `app/memory/consistency.py` | запобіжник |
| `app/agent/incident_context.py` | контекст справи з аліасами |
| `app/agent/incident_chat.py` | `IncidentChat.handle(incident_id, text)` → повідомлення + пропозиції в одній транзакції |
| `app/llm/ollama.py` | необов'язковий `format` |
| `app/memory/incident_cli.py` | команди 7.1 |
| `app/views/home.py`, `app/memory/home_view.py` | чат і картки (M5b) |

## 9. Тести (без справжньої моделі: `FakeProvider` з готовим JSON)

1. Міграція v2→v3 на копії з даними: є резервна копія, рядки збережено, `foreign_keys`; гард реальної БД не чіпає.
2. Валідація: кожен код помилки має свій тест; невідомий аліас; 4 пропозиції за хід.
3. Невалідний JSON або порожня відповідь: повідомлення збережено з `parse_status`, пропозицій 0, нічого не впало.
4. **Регресія «Chrome»:** гіпотеза `claim top_process cpu chrome`, доказ top-5 з `yes`, пропозиція «E1 supports H» → `inconsistent`, прийняти не можна; ручний `incident link … supports` відхиляється без `--override`; з `--override` проходить, і в журналі є подія `override`.
5. Узгоджена пропозиція → зв'язок `created_by = user`, гіпотеза стає `supported` через правило R3.
6. Прийняття застарілої пропозиції → `rejected` з `decided_by = rule` і причиною `stale`.
7. Закриття справи → усі `pending` стають `expired` (rule) з подіями в журналі.
8. LLM ніде не ставить статус: `accept` з `actor="llm"` викликає `ActorNotAllowed`.
9. Контекст справи: ліміт символів, аліаси стабільні, гіпотези не обрізаються.

## 10. Етапи й порядок

| Етап | Зміст | Готово, коли |
|---|---|---|
| **M5a** | міграція 3, моделі, валідація, запобіжник (і для ручного link), `IncidentChat`, CLI, тести | `incident chat` працює з `qwen3.5:4b`, тести зелені |
| **M5b** | чат і картки на Головній | прийняти/відхилити з UI, ручна перевірка на справі CPU |
| **M5c** | переклад | картки українською |
| Case study 003 | сценарій CPU (20 × `yes`) + приманка: перевірити, чи LLM запропонує хибний зв'язок і чи спіймає його запобіжник | звіт у проєкті |

## 11. Рішення, які має погодити Соня

| # | Питання | Рекомендація |
|---|---|---|
| Р1 | Узгоджений LLM-зв'язок: підтверджує людина чи правило ставить сам? | **людина, в один клік**: усі LLM-записи проходять через рішення людини, правило лише фільтрує |
| Р2 | Перевірки від LLM (тільки читання): після кліку чи автоматично? | **після кліку** (менше несподіванок, а частка прийнятих перевірок стає метрикою) |
| Р3 | Запобіжник також для ручного `incident link`? | **так**, з `--override --reason` |
| Р4 | Переклад у M5 (M5c) чи пізніше? | **у M5c**, але після M5a/M5b |
| Р5 | Поле `hypotheses.claim` додаємо в цій міграції? | **так**: без нього запобіжник не перевіряє зміст |

## 12. Рішення після звірки з кодом (13.12, відповідь Claude Code)

| # | Питання | Рішення |
|---|---|---|
| K1 | `memory_events` має CHECK на entity_type/event | **Журнал не перебудовуємо** (ризик для даних диплому). `llm_proposals` сам є журналом пропозицій: у пропозиції лише один перехід (pending → фінальний), після рішення рядок не змінюється, `decided_by/decision_reason/decided_at` зберігають слід. Записи, створені з пропозиції, пишуть звичайні події `created` / `linked` з reason `proposal prop_…`. Override = подія `linked` для memory_relation з reason, що починається з `OVERRIDE:`. Фіксуємо як C16. |
| K2 | префікси msg/prop | додати в `ids.py` і `repository.ID_PREFIXES` |
| K3 | claim і Memory Map | `MEMORY_SCHEMA_VERSION = 3` і в `repository.py`, і в `map/reader.py` |
| K4 | слабка перевірка копії | **перший пункт M5a:** `_verify_backup` = `user_version` + `integrity_check` + кількість рядків кожної таблиці дорівнює оригіналу |
| K5 | справа `open` | чат справи і всі пропозиції — **лише `investigating`**. Для `open` UI показує «Почати розслідування». Перевірку статусу для `propose_hypothesis` перенести в репозиторій |
| K6 | override, «жива» гіпотеза для дубліката | `link_evidence(..., override=False)`. Дублікат гіпотези — збіг нормалізованого тексту з **будь-якою** гіпотезою справи, включно з refuted; у помилці назвати аліас і статус («already refuted: H2») |
| K7 | `run_read_check` не атомарний | допустимо. Ідемпотентність: reason дії = `proposal prop_…`; `accept_proposal` для check спершу шукає дію з цим reason і, якщо вона є, лише завершує пропозицію (`result_id`), не запускаючи інструмент вдруге |
| K8 | запобіжник і payload | `truncated` → `not_checkable`; `sort_by` брати з payload; ім'я: збіг без урахування регістру, **рівне або починається з** claim (Linux обрізає імена до 15 символів), без словника синонімів. Відсутність у топі-N достатня для contradicts, бо claim = «найбільший споживач». Порівнювати з уже санітизованим payload |
| K9 | Ollama | `format` у Protocol поруч із `think`; FakeProvider так само; `think=False` жорстко в IncidentChat; порожня відповідь → `llm_error`; `latency_ms` міряє IncidentChat (`time.monotonic`); raw_preview лише для invalid_json/schema_error; `reply` першим полем схеми |
| K10 | запис на Головній | так, MemoryRepository для чату — друге місце запису (після open_incident) |
| R-міграція | реальна БД | **окремий ручний крок:** зупинити таймер Collector → ручна копія + перевірка за вмістом → `main.py init-db` → перевірка → запустити таймер. До цього UI нової версії не запускати |
| R-Streamlit | перезапуск фрагмента | повідомлення й пропозиції зберігати в БД одразу після відповіді LLM, до будь-якого `st.*`; кнопки ідемпотентні: не-pending → «вже вирішено» |
| R-актор | хто в журналі | лишаємо C7: автор змісту — `llm` (origin/initiator), рішення людини — у `llm_proposals.decided_by = user`. Так видно і хто запропонував, і хто дозволив |
| R-транзакція | expire при закритті | внутрішній `_expire_pending(connection, …)` у тій самій транзакції, що `change_incident_status` |

## 13. Оновлення після безпеки даних (14.12)

З 13.12 у коді є шифрування БД, санітизація при записі та правило зберігання даних (`docs/db_encryption_report.md`). Що це змінює для M5:

| # | Що | Рішення |
|---|---|---|
| S1 | Драйвер БД | усі з'єднання, `Row` і класи помилок — лише з `app/core/db_driver.py` (статичний тест це перевіряє) |
| S2 | Міграція v3 | іде через `ensure_schema()` на **зашифрованій** реальній БД; копія перед міграцією зашифрована тим самим ключем і перевіряється за вмістом (`user_version`, `integrity_check`, рядки). Реальну БД мігрує Соня вручну: зупинити Collector → `db status` → `init-db` → перевірка → запуск Collector |
| S3 | Санітизація нових полів | `incident_messages.content`, `llm_proposals.payload / rationale / validation_errors / consistency_reason / decision_reason`, `translations.text`, `hypotheses.claim` додати в `SANITIZED_FIELDS`; структурний тест упаде, якщо поле не класифіковане |
| S4 | Тести | нові набори M5 проганяються в обох режимах БД (plain / encrypted), як набори пам'яті |
| S5 | Retention | `incident_messages` і `llm_proposals` — таблиці пам'яті, retention їх не чіпає (тест) |
| S6 | Правило | нічого з `data/` не видаляти без рішення Соні |
