# Memory M4 — звіт: гіпотези, зв'язки evidential і правила статусів

*08.12.2026. Крок M4 з `docs/MEMORY_DATA_MODEL_v1.md` (розд. 3, інв. 3–5; розд. 6; C3, C8–C11, C14, C15). План — `docs/memory_m4_plan.md`, погоджено 08.12.2026 зі зміною Q1: змішані докази дають `testing`, а не `refuted`. Q2–Q6 — як рекомендовано; відкликаний зв'язок отримує `refuted` з reason і не видаляється.*

## 1. Коротко

- **Правила (C3)** — чиста функція `decide()` у `app/memory/hypothesis_rules.py`, `actor = rule`. Вона дивиться на **живі** (не `refuted`) зв'язки `supports` / `contradicts` від evidence цього інциденту:

| Правило | Умова | Статус |
|---|---|---|
| R1a | є tool `supports` **і** tool `contradicts` | `testing`, reason `conflicting evidence: supports … ; contradicts …` |
| R1b | є tool `contradicts`, немає tool `supports` | `refuted` |
| R2 | є `contradicts` не з інструмента | `testing`: блокує `supported` (інв. 4), але не спростовує |
| R3 | є tool `supports` (для `origin = memory` — лише нова перевірка, C10) | `supported` |
| R4 | інакше | без змін (`testing`) |

- **Зв'язок і правило записуються в одній транзакції.** Якщо зміну статусу буде відхилено (наприклад, C14), зв'язок теж не запишеться.
- Шлях між статусами не змінився: з `proposed` і з фінальних статусів гіпотеза потрапляє в ціль лише через `testing`. Фінальну гіпотезу правило рухає лише після **нового** зв'язку (C11(а)); `retest` від користувача — це C11(б).
- **`check --hypothesis`**, якщо перевірка дала evidence, переводить гіпотезу `proposed → testing` (`rule`, reason `check act_… produced evidence ev_…`). Перевірка з помилкою або фінальна гіпотеза — статус не змінюється.
- **CLI:**
  - `incident hypothesis add / list / conclude <hyp> inconclusive --reason / retest <hyp> --reason`;
  - `incident link <ev> supports|contradicts <hyp> [--reason]`;
  - `incident link refute <rel> --reason`.

  Усі ці команди виконує `user`. Id можна давати префіксами. `incident show` показує під кожною гіпотезою її статус, reason, поточне рішення правил (якщо воно відрізняється від статусу), докази зі зв'язками і перевірки.
- Кожна зміна статусу записується в `memory_events` з reason: у правил там є id evidence і зв'язку, у `check` — id дії та evidence, у користувача — його текст.
- LLM, AgentCore, tools, monitoring і схему не змінено; міграції немає.
- `pytest -q` → **665 passed, 47 subtests passed** (27 файлів; було 614). `git diff --check` — чисто.

## 2. Файли

| Файл | Що |
|---|---|
| `app/memory/hypothesis_rules.py` (новий) | `LinkedEvidence`, `Decision`, `decide()` |
| `app/memory/repository.py` | `link_evidence`, `refute_evidence_link`, `retest_hypothesis`, `conclude_hypothesis`, `assess_hypothesis` (лише читання), `resolve_id`, `RuleOutcome`. Внутрішні `_set_hypothesis_status`, `_set_relation_status`, `_insert_relation`, `_apply_rules`: наявні публічні методи працюють через них без зміни поведінки |
| `app/memory/diagnostics.py` | `proposed → testing` після `check --hypothesis` з evidence; `CheckOutcome.hypothesis` |
| `app/memory/incident_cli.py` | `hypothesis …`, `link …`, `format_rule_outcome`, розширений `show`; `check --hypothesis` приймає префікс |
| `tests/test_hypothesis_rules.py` (новий) | 14 тестів |
| `tests/test_memory_m4.py` (новий) | 25 тестів |
| `tests/test_incident_cli.py` | +12 тестів M4; 2 тести M3 оновлено (розд. 5) |
| `README.md`, `AGENTS.md` | команди і статус M4 |

## 3. Рішення, ухвалені під час реалізації

1. **LLM не може створювати зв'язки, що запускають правила.** `link_evidence` відхиляє `actor = llm`. Інакше «зв'язок, який стверджує LLM», через правило став би `supported`, а це суперечить інв. 3. Звичайний `link()` з M1, де LLM створює лише `asserted`, лишився, але правил не запускає. Як LLM пропонуватиме зв'язки, вирішуємо в M5.
2. **Один доказ дає один живий зв'язок із гіпотезою.** Повтор або протилежний напрям — помилка з підказкою «refute that link first».
3. **`link refute` не повертає фінальну гіпотезу назад.** Правило перераховується, але для фінальної гіпотези вивід каже «stays …; the rules now give …» і радить `hypothesis retest`: C11 вимагає *нового* зв'язку. Для гіпотези в `testing` наслідок застосовується одразу; наприклад, після відкликання `supports` у конфлікті вона стає `refuted`.
4. **`retest` відхиляється, якщо правила на поточних доказах повернули б той самий статус** («gives supported again; refute a link or add evidence first»). Так у журналі не з'являються холості пари `supported → testing → supported`.
5. **`conclude … inconclusive` — лише з `testing`.** Для `proposed` підказка така: спершу `check --hypothesis` або зв'язок. Пряма заборона `supported → inconclusive` — з переходів специфікації.
6. **Гіпотези, зв'язки, refute, retest і conclude — лише для інцидентів у `investigating`** (Q6).
7. **Якість доказу** (`fresh` / `partial`) на рішення не впливає (як у плані), але показується в `show`.

## 4. Наскрізна перевірка

Виконано на копії реальної БД у scratchpad. Таблиці пам'яті справжньої бази порівняно за вмістом до і після — без змін.

1. `hypothesis add` → `hyp_…`, `proposed`.
2. `check get_disk_usage --hypothesis <префікс>` → evidence `Disk usage 55.5% …`, гіпотеза `testing`.
3. `link ev supports hyp` → `testing → supported` (rule, reason з `ev_…` / `rel_…`).
4. `check get_process_info pid=1` + `link ev contradicts hyp` → `supported → testing` (rule, reason `new evidence … ; conflicting evidence: supports …; contradicts …`).
5. `hypothesis list` → `testing  user  1  1`.
6. `hypothesis conclude … inconclusive --reason …` → `testing → inconclusive` (user).
7. `show` → reason користувача, `rules now: testing (R1a: conflicting evidence …)`, обидва докази зі зв'язками, перевірка.

## 5. Зміни в наявних тестах

- M3-тест `check … --hypothesis` очікував, що гіпотеза лишиться `proposed`. За M4 вона стає `testing`, тож тест оновлено.
- M3-тест неіснуючої гіпотези чекав повідомлення `does not exist`. Тепер `--hypothesis` проходить через `resolve_id`, і повідомлення — `no hypothesis matches`.
- Інші тести M1–M3 не змінювались. Рефакторинг внутрішніх методів пройшов повну регресію (614) ще до нових тестів.

## 6. Тести (нові, 51)

- **`decide()` (14):**
  - R1a / R1b / R2 / R3 / R4;
  - змішані докази — це конфлікт, а не спростування;
  - `supports` не з інструмента нічого не підтверджує і конфлікту не створює;
  - тексти reason з id;
  - `origin = memory`: старий доказ не рахується, новий рахується.
- **Repository (25):**
  - `proposed → testing → supported`; лише `contradicts` дає `refuted`;
  - **конфлікт дає `testing` із reason «conflicting evidence»**; після відкликання `supports` гіпотеза стає `refuted`;
  - нові докази під час конфлікту нічого не змінюють, але рішення повідомляється;
  - `conclude`;
  - доказ того ж напряму на фінальну гіпотезу нічого не змінює;
  - `inconclusive` змінюється лише після нового зв'язку;
  - усі reason правил містять `ev_` і `rel_`;
  - недійсні зв'язки й неактивний інцидент — без записів;
  - **атомарність** (C14 відкочує і зв'язок);
  - refute (зв'язок лишається, `blocked`), retest після refute, відмова в холостому retest;
  - refute / retest / conclude — лише `user`; reason обов'язковий; conclude лише з `testing`;
  - гіпотеза з пам'яті (C10);
  - `check --hypothesis`: `proposed → testing`; з помилкою — без змін; фінальна — без змін;
  - `assess` лише читає; префікси id.
- **CLI (12):**
  - `add` / `list`; кирилиця і неактивний інцидент дають код 1;
  - **наскрізний сценарій** check → link supports → link contradicts (конфлікт) → link refute → show і рівно 4 події правил;
  - refute фінальної гіпотези → retest;
  - conclude;
  - 6 випадків неправильного використання дають код 2;
  - 4 помилки `link` дають код 1 без записів.

## 7. Що далі

- **M5 — Incident Chat:** LLM пропонує гіпотези й перевірки; вирішити, як LLM пропонує зв'язки (див. розд. 3, п. 1).
- **M6:** `root_cause_hypothesis_id` (C14) і consolidation у knowledge.
- **Backlog B1 / B2** (`docs/BACKLOG.md`).
