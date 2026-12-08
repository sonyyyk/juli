# Memory M4 — план: гіпотези, зв'язки evidential і правила статусів

*08.12.2026. Крок M4 з `docs/MEMORY_DATA_MODEL_v1.md`: розд. 3 (інваріанти 3–5), розд. 6, розд. 9 (C3, C8–C11, C14, C15). План погоджено 08.12.2026 зі зміною Q1 (розд. 11). Пункти, що уточнюють специфікацію, позначено ⚠️.*

## 1. Мета

Перейти від **запобіжників** M1 (repository відхиляє недозволений перехід) до **правил** (C3): код сам переводить гіпотезу в `testing`, `supported` чи `refuted` за доказами. Користувач додає гіпотези, пов'язує докази з гіпотезами і завершує розслідування гіпотези як `inconclusive`.

LLM і AgentCore не змінюються (M5). Схема БД теж не змінюється, міграції немає.

## 2. Що вже є (M1–M3)

| Є | Де |
|---|---|
| `propose_hypothesis` (`user` дає `origin = user`); кирилиця в `statement` відхиляється (C12) | `repository.py`, `models.py` |
| `change_hypothesis_status` із запобіжниками: інв. 4 / 5, C9, C10, C11 (`_check_can_retest`), C14 | `repository.py` |
| `link()`: `supports` / `contradicts` — лише `evidential` (C15); LLM — лише `asserted` | `repository.py` |
| «Живі» зв'язки = `supports` / `contradicts` зі `status != refuted` | `_live_links_to` |
| Evidence з tool_result дії цього інциденту (M3); `check --hypothesis` записує `hypothesis_id` дії | `diagnostics.py` |

**Бракує:**
- правил, які самі змінюють статус;
- CLI для гіпотез і зв'язків;
- атомарності «зв'язок + наслідок для статусу»;
- показу доказів біля гіпотез у `show`.

## 3. Правило статусу гіпотези (детерміноване, `actor = rule`)

Чиста функція `decide(hypothesis, live_links, evidence) -> Decision(target, reason)` у новому модулі `app/memory/hypothesis_rules.py`. Вона не працює з БД, тож легко тестується.

Вхідні дані — **живі** зв'язки (`status != refuted`) від evidence **цього** інциденту до гіпотези:
- **S** — `supports` від evidence із `source_type = tool_result`. Для `origin = memory` враховуються лише «нові перевірки» (C10: дія цього інциденту, tool_result створено після гіпотези).
- **C_tool** — `contradicts` від evidence з `tool_result`.
- **C_other** — `contradicts` від іншого evidence (`observation` / `user`). Через CLI такого evidence зараз не буває, але repository його допускає.

Рішення, в порядку пріоритету:

| # | Умова | Ціль | `reason` (приклад) |
|---|---|---|---|
| R1 | є C_tool | `refuted` | `rule: contradicted by tool evidence ev_c1 (rel_…)` |
| R2 | є C_other | `testing` | `rule: contradicting evidence ev_o1 is not from a tool; stays testing` |
| R3 | є S | `supported` | `rule: supported by tool evidence ev_a, ev_b; no unrefuted contradicts` |
| R4 | інакше | `testing` | — (немає доказів жодного напрямку: статус не змінюється) |

- R1 відповідає твоєму правилу «є contradicts → refuted»: **змішані** докази (і `supports`, і `contradicts`) дають `refuted`. Це узгоджено з інв. 4 — `supported` неможливий за наявності неспростованого `contradicts`. ⚠️ Див. Q1.
- R2 — уточнення: `contradicts` не з інструмента блокує `supported` (інв. 4), але сам гіпотезу не спростовує. Логіка така ж, як із `supports`: статус ставлять докази інструментів. ⚠️ Див. Q2.
- Якість доказу (`fresh` / `partial` / `stale`) на рішення не впливає: специфікація цього не вимагає. Якість показується в `show`.

### 3.1. Як ціль застосовується до поточного статусу

Переходи специфікації не змінюються: `proposed → testing → supported | refuted | inconclusive`, а повернення у `testing` — лише за C11.

| Поточний | Ціль ≠ поточного | Що робить правило (усе — `rule`, кожен крок — подія з `reason`) |
|---|---|---|
| `proposed` | будь-яка | `→ testing` (reason: доказ, що спричинив оцінку), потім `→ ціль`, якщо ціль ≠ `testing` |
| `testing` | `supported` / `refuted` | `→ ціль` |
| `supported` / `refuted` / `inconclusive` | інша | `→ testing` (C11: є новий зв'язок, створений після останньої зміни статусу), потім `→ ціль`, якщо ціль ≠ `testing` |
| будь-який | = поточного | нічого (без подій) |

Наприклад, гіпотеза `supported`, і з'являється новий `contradicts` від tool evidence. Тоді в журнал потрапляють дві події від `rule`: `supported → testing` (reason `new evidence ev_x linked (rel_y)`) і `testing → refuted` (reason `contradicted by ev_x`).

- `inconclusive`, поставлений користувачем, правило змінює **лише** після нового зв'язку. Це і є C11(а).
- Якщо гіпотеза — `root_cause_hypothesis_id` інциденту (C14), repository відхилить зміну, і вся операція відкотиться. Через CLI root cause зараз не задається, тож на практиці цей випадок не трапиться.

### 3.2. Коли запускається правило

- **Після створення зв'язку** — у **тій самій транзакції**. Якщо правило впаде, зв'язок теж не запишеться.
- Після `check --hypothesis` — лише `proposed → testing` (розд. 4.4). Evidence без зв'язку не має напрямку, тож ціль R1–R3 не змінюється.
- Правило ідемпотентне: повторна оцінка без нових зв'язків нічого не пише.

## 4. Зміни repository

1. `_change_hypothesis_status(connection, now, …)` — внутрішня версія наявного `change_hypothesis_status` з усіма запобіжниками. Публічний метод працює як раніше, але через неї.
2. `link_evidence(evidence_id, relation, hypothesis_id, actor, reason=None) -> LinkOutcome` — одна транзакція: перевірки → `link()`-запис → оцінка правила → 0–2 зміни статусу. Що перевіряється:
   - `relation` — лише `supports` / `contradicts`; клас завжди `evidential`;
   - evidence і гіпотеза належать **одному** інциденту;
   - інцидент у статусі `investigating`;
   - між цією парою ще немає живого зв'язку `supports` / `contradicts`. Повтор — помилка; протилежний напрям з того самого доказу — теж помилка.

   Статус нового зв'язку — `asserted`. Правило рахує всі живі зв'язки (`asserted` і `verified`), як і наявний `_check_can_support`.
3. `apply_hypothesis_rules(hypothesis_id, trigger)` — та сама оцінка окремо, у своїй транзакції. Потрібна для 4.4 і для тестів.
4. **`check --hypothesis`** (`diagnostics.run_read_check`): після запису evidence, якщо гіпотеза `proposed` → `testing` (`rule`, reason `check act_… produced evidence ev_…`). Якщо гіпотеза вже у фінальному статусі, `check` її статус **не** змінює: за C11 правило повертає гіпотезу в `testing` лише після нового зв'язку, а не після перевірки. ⚠️ Див. Q3 щодо `failed` check.
5. `resolve_id(entity_type, reference)` — узагальнення `resolve_incident_id` для `hyp_` і `ev_`: повний id або унікальний префікс від 8 hex-символів.

## 5. CLI

```
main.py incident hypothesis add <inc> "<statement>" [--reason TEXT]
main.py incident hypothesis list <inc>
main.py incident hypothesis conclude <hyp> inconclusive --reason TEXT
main.py incident link <evidence> supports|contradicts <hypothesis> [--reason TEXT]
```

- **`add`:** `actor = user`, отже `origin = user`, статус `proposed`. Statement англійською (C12: кирилиця → код 1). Дозволено лише для інцидентів у `investigating`; для `open` і закритих — помилка з підказкою, як у `check`. Друкує id і підказку: `main.py incident check <inc> <tool> --hypothesis <hyp>`.
- **`list`:** таблиця `ID  STATUS  ORIGIN  +S  -C  STATEMENT`, де `+S` / `-C` — кількість живих `supports` / `contradicts`.
- **`conclude … inconclusive`:**
  - лише `user` (C8);
  - `--reason` обов'язковий, порожній → код 1;
  - лише зі статусу `testing`: з `proposed` — помилка «спершу перевірка»; з фінального — помилка. Специфікація не дозволяє `supported → inconclusive` напряму.
  - Інші значення (`supported` / `refuted`) у `conclude` **не** додаю: ти просила лише `inconclusive`. Підтвердження `supported` користувачем (C9) лишається в repository.
- **`link`:**
  - зв'язок створює `user`, статус `asserted`, клас `evidential`;
  - виводить зв'язок і результат правила (`hyp_… testing -> refuted (rule: contradicted by ev_…)` або `status unchanged: testing`);
  - помилки — код 1, без записів.
- **`incident show`:** блок гіпотез розширюється:

```
Hypotheses (2):
  hyp_…  refuted    origin user  Journal logs fill the disk
    reason: rule: contradicted by tool evidence ev_… (rel_…)
    supports     ev_…  fresh  Disk usage 89.3% (11.00 GiB free of 100.00 GiB)  rel_… asserted by user
    contradicts  ev_…  fresh  Process 812 (journald): sleeping, RSS 30.00 MiB  rel_… asserted by user
    checks       act_… get_disk_usage succeeded, act_… get_process_info(pid=812) succeeded
  hyp_…  testing    origin user  …
    no linked evidence
```

Блок `Evidence (N)` з M3 лишається; біля кожного доказу додається, з якими гіпотезами він пов'язаний.

## 6. Журнал (інв. 7)

Кожна зміна статусу гіпотези пишеться як `status_changed`, з `actor` (`rule` / `user`) і **непорожнім `reason`**:
- для правила `reason` завжди містить id evidence і зв'язку;
- для `check` — id дії та evidence;
- для `conclude` — текст користувача.

Створення зв'язку — подія `linked` (`user`, reason — `--reason` або `null`). У `list_incident_events` зв'язки вже потрапляють (M2).

## 7. Файли

| Файл | Зміна |
|---|---|
| `app/memory/hypothesis_rules.py` | новий: `decide()`, `Decision` |
| `app/memory/repository.py` | `_change_hypothesis_status`, `link_evidence`, `apply_hypothesis_rules`, `resolve_id` |
| `app/memory/diagnostics.py` | `proposed → testing` після `check --hypothesis` |
| `app/memory/incident_cli.py` | `hypothesis add / list / conclude`, `link`, розширений `show` |
| `tests/test_hypothesis_rules.py` | новий: чиста функція, таблиця випадків |
| `tests/test_memory_m4.py` | новий: repository + правила в транзакції, інваріанти |
| `tests/test_incident_cli.py` | CLI |
| `README.md`, `AGENTS.md`, `CLAUDE.md`, `docs/memory_m4_report.md` | після реалізації |

Не змінюються: `app/agent/*`, `app/llm/*`, `app/tools/*`, `app/monitoring/*`, схема.

## 8. Тести

- **`decide()`:**
  - R1–R4;
  - змішані докази → `refuted`;
  - спростований (`refuted`) зв'язок не враховується;
  - `supports` від не-tool evidence → лишається `testing`;
  - `origin = memory`: старий доказ не рахується, нова перевірка рахується (C10);
  - evidence іншого інциденту ігнорується.
- **Застосування (repository):**
  - усі рядки таблиці 3.1, включно з двокроковими переходами через `testing`;
  - кожна подія має `actor = rule` і reason з id evidence / зв'язку;
  - ідемпотентність — повторна оцінка без нових зв'язків не дає подій;
  - `inconclusive` → новий зв'язок → правило;
  - атомарність: якщо зміна статусу відхилена (root cause, C14), зв'язок теж не записаний.
- **`link_evidence`:**
  - evidence чужого інциденту, повтор пари, протилежний напрям, інцидент не `investigating`, `relation` ≠ supports/contradicts → помилка без записів;
  - LLM не може використати `link_evidence` для зміни статусу: правило завжди виконується як `rule`, а зв'язок від `llm` лише `asserted` (C8). Сам `llm` через CLI недоступний.
- **`check --hypothesis`:**
  - `proposed → testing` з reason на `act_` / `ev_`;
  - фінальна гіпотеза не змінюється;
  - `failed` check — згідно з Q3.
- **CLI:**
  - `add`: статус `proposed`, `origin = user`; кирилиця → 1; неактивний інцидент → 1;
  - `list`;
  - `conclude`: без `--reason` → 2, порожній → 1, з `proposed` / фінального → 1;
  - `link`: вивід результату правила, префікси id;
  - `show`: докази біля гіпотез.
- **Наскрізний сценарій:** `add` → `check --hypothesis` (`testing`) → `link supports` (`supported`) → другий `check` → `link contradicts` (`supported → testing → refuted`). Журнал: рівно очікувані події з reason.
- Без LLM / AgentCore («вибухаючі» заглушки).
- Повний `pytest -q`, `git diff --check`; ручна перевірка на копії БД у scratchpad.

## 9. Реальна база

Схема не змінюється. Сама я на `data/juli.db` нічого не запускатиму.

## 10. Питання

| # | Питання | Рекомендація |
|---|---|---|
| Q1 ⚠️ | Змішані докази (`supports` + неспростований `contradicts`) → `refuted`, як у твоєму правилі? | **так**: один неспростований контрдоказ від інструмента важить більше за підтвердження (фальсифікація). Узгоджено з інв. 4. Альтернатива — лишати `testing` до рішення користувача |
| Q2 ⚠️ | Чи спростовує `contradicts` від evidence не з інструмента (observation / user)? | **ні** — лише блокує `supported` і лишає `testing` (симетрично до `supports`: статус ставлять докази інструментів). Через CLI такого evidence зараз немає |
| Q3 | `check --hypothesis` з результатом `error` (evidence немає): переводити `proposed → testing`? | **ні**: reason має посилатися на evidence, а його немає. Дія з `hypothesis_id` однаково записана |
| Q4 | Зв'язок до гіпотези в `proposed`: правило спершу переводить її в `testing` (reason — цей доказ)? | **так** (рядок 1 таблиці 3.1) |
| Q5 | Помилковий `contradicts` назавжди тримає гіпотезу `refuted`. Додати `incident link refute <rel> --reason` (user: `asserted → refuted`) і `incident hypothesis retest <hyp> --reason` (user, C11(б))? | **так, у M4**: обидві команди в межах специфікації, без них «неспростований» не має сенсу в CLI. Після `refute` правило саме гіпотезу не повертає (C11 вимагає *нового* зв'язку), тож потрібен `retest` від користувача |
| Q6 | Чи можна додавати гіпотези й зв'язки лише в `investigating`? | **так**, як `check` |

## 11. Рішення (08.12.2026)

- **Q1 змінено.** Змішані докази (живі `supports` **і** `contradicts` від tool evidence) → гіпотеза лишається / стає `testing` з reason `conflicting evidence: …` (id доказів і зв'язків). `refuted` — лише коли є живий `contradicts` від tool evidence і **немає** живого `supports` від tool evidence. Конфлікт розв'язує користувач (`conclude … inconclusive` або `link refute`) або нові докази. Отже, рядок R1 таблиці розд. 3 розділяється на R1a (конфлікт → `testing`) і R1b (`refuted`).
- Q2–Q6 — як рекомендовано. Q5: відкликаний зв'язок не видаляється, а отримує `status = refuted` з обов'язковим reason; `link refute` і `hypothesis retest` — лише `user`.
