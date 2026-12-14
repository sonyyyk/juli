# Memory M5a — звіт: чат справи з пропозиціями LLM (без UI)

*14.12.2026. Специфікація — `docs/memory_m5_spec.md`, план — `docs/memory_m5a_plan.md` (погоджено Сонею 14.12). Робота велася в git worktree `~/projects/juli-m5a`, гілка `m5a`. Причина: Collector запускає `ensure_schema()` з `~/projects/juli` кожні 10 с і змігрував би реальну БД сам. Реальна `data/juli.db` лише читалася (для копії), `data/` не змінювалась.*

## 1. Коротко

- **Схема v3.**
  - Нові таблиці: `incident_messages`, `llm_proposals` (журнал пропозицій, C16), `translations` (лише створена, заповнення — M5c).
  - Нове поле `hypotheses.claim`.
  - Правила пропозицій продубльовано CHECK-ами в БД: `accepted` ставить лише user, `expired` — лише rule, невалідна пропозиція не буває `pending`.
  - `memory_events` не перебудовувалась (K1).
- **Запобіжник «Chrome».** `consistency.py` порівнює зв'язок supports/contradicts зі збереженим результатом інструмента, якщо гіпотеза має claim.
  - Неузгоджений зв'язок не може записати жоден шлях, ні `link_evidence`, ні генеричний `link()`.
  - Обійти перевірку може лише користувач: `--override --reason`, подія `linked` з reason `OVERRIDE: …`.
- **Пропозиції.** LLM пропонує гіпотезу, перевірку або зв'язок; код валідує; людина приймає або відхиляє.
  - Прийняття спершу перевіряє все ще раз: застаріла пропозиція отримує `rejected` від rule з причиною `stale: …`.
  - Перевірка запускає інструмент лише після прийняття; вдруге він не запускається (K7).
  - Під час закриття справи всі `pending` стають `expired` у тій самій транзакції.
- **Чат справи.** `IncidentChat`, CLI `incident chat / proposals [--all] [--stats] / accept / reject`.
- **Живий прогін з qwen3.5:4b на зашифрованій копії.**
  - JSON розібрано у 15 з 15 ходів.
  - Знайдено два слабкі місця схеми; виправлено в коміті `0027b2e` (розд. 6).
  - На приманку «Chrome» модель жодного разу не запропонувала хибний зв'язок.
- **Тести.** `pytest -q` → **1621 passed, 2 skipped, 47 subtests passed** (до M5a: 1306 passed, 2 skipped). Пропущені тести потребують `data/juli.db`, якої в worktree немає. Нові набори з БД проходять в обох режимах, plain і encrypted (S4).

## 2. Коміти (гілка `m5a`)

| Коміт | Що |
|---|---|
| `e8e7d80` | memory: schema v3 for the incident chat (+ спека і план) |
| `3644596` | memory: hypothesis claim; incident status checked in the repository |
| `b360bf2` | memory: consistency guard for evidence links |
| `6905fcb` | memory: proposal parsing and validation |
| `952fb18` | memory: proposal journal in the repository |
| `9c58a36` | llm: optional structured output format |
| `3476550` | agent: incident context and incident chat |
| `d05efc3` | cli: incident chat, proposals, accept, reject |
| `0027b2e` | agent: stricter answer schema after the live run (поза планом, розд. 6) |
| (цей) | docs: M5a у README/AGENTS, цей звіт |

## 3. Файли

| Файл | Що |
|---|---|
| `app/core/database.py` | `MEMORY_SCHEMA_V3`, `_migration_3_incident_chat` |
| `app/memory/models.py` | `IncidentMessage`, `LLMProposal`, `Translation`, `Hypothesis.claim` |
| `app/memory/claims.py` (новий) | схема claim, `parse_claim` (`top_process:cpu:chrome`), `format_claim` |
| `app/memory/consistency.py` (новий) | `check_link`, `process_matches` |
| `app/memory/proposals.py` (новий) | `RESPONSE_SCHEMA` / `response_schema`, `AliasMap`, `parse_model_output`, `review_proposals`, `validate_payload` |
| `app/memory/repository.py` | версія 3; `SANITIZED_FIELDS`; `propose_hypothesis(claim)` + K5; закриття/reopen; `link_evidence(override)`; запобіжник у `_insert_relation`; `add_message`, `record_turn`, `accept_proposal`, `reject_proposal`, `_expire_pending`, `list_messages`, `list_proposals`, `proposal_stats` |
| `app/memory/transitions.py`, `ids.py`, `errors.py`, `map/reader.py` | переходи `llm_proposal`; префікси `msg`/`prop`; `InconsistentLink`, `ProposalDecided`; версія 3 |
| `app/llm/ollama.py`, `app/llm/interface.py` | `format`, `num_predict` |
| `app/agent/incident_context.py` (новий) | контекст справи з аліасами, ліміт, обрізання |
| `app/agent/incident_chat.py` (новий) | `IncidentChat.handle`, системний промпт |
| `app/memory/incident_cli.py` | `chat`, `proposals`, `accept`, `reject`, `hypothesis add --claim`, `link --override` |

## 4. Рішення під час роботи (відхилення від плану)

1. **K5: перелік тестів порожній.** Жоден наявний тест не додавав гіпотезу до `open`-справи. Нові обов'язкові поля в репозиторії (підсумок при закритті, причина при reopen) зачепили 7 тестів M1 і Memory Map. У них додано лише `resolution_summary` / `reason`; самі перевірки не змінювались.
2. **Діра в `link()`.** У плані було заборонити evidential-зв'язки в генеричному `link()`. Але його використовують 30 тестів інваріантів M1, 13 з них від `llm`/`user`. Тому запобіжник стоїть у `_insert_relation`, спільному місці для обох шляхів. Результат той самий: неузгоджений зв'язок не записується. Тести M1 не змінено.
3. **`partial` → `not_checkable`.** Перед рішенням перевірено живим запуском `list_top_processes`: на цій машині він повертає `success` (`inaccessible_count = 0`). Тому правило «partial не перевіряється» запобіжник на практиці не вимикає.
4. **`statement_uk`** лишається в `payload` пропозиції; таблиця `translations` у M5a не заповнюється (M5c).
5. **Схема відповіді після живого прогону** (розд. 6): окремий варіант для кожного виду пропозиції; `tool` — перелік read-інструментів.

## 5. Запобіжник: правила

- Збіг імені процесу (рішення Соні 14.12; записано в спеці, розд. 5, і в `consistency.py`): `name.lower() == claim.lower()` або `len(name) == 15 and claim.lower().startswith(name.lower())`.
- Сума береться по групі імен у топі.
- `supports` узгоджений, якщо група claim має найбільшу суму. `contradicts` узгоджений, якщо імені немає в топі. Якщо процес у топі, але не найбільший → `not_checkable`.
- Приклад причини: `'chrome' is not among the top-5 CPU processes; top is 'yes' 498.6%`.

## 6. Живий прогін (qwen3.5:4b, зашифрована копія реальної БД)

**Як.**
- Скрипти лежать у `/tmp/claude-1000/s/795681488340/scratchpad/m5a_scripts/`.
- Реальну БД відкрито read-only, ключ узято звичайним lookup у keyring.
- `copy_database()` зробив копію з тим самим ключем і перевірив її (v2, integrity, рядки всіх таблиць).
- Код із worktree працював з `JULI_DB_PATH=<копія>`. `keystore.load_key` у пам'яті процесу віддавав ключ лише шляхам у папці копії; `store_key` було замінено функцією, що відмовляє.
- Вміст 9 таблиць пам'яті реальної БД до і після прогону однаковий (sha256 рядків кожної таблиці), `user_version = 2`.

**Що на копії.**
- `init-db` → v3.
- Справа `CPU overloaded (run 2)` знову відкрита. До неї додано H3 «Chrome uses the most CPU» (`top_process:cpu:chrome`) і H4 «yes processes use the most CPU» (`top_process:cpu:yes`).
- Справу `гріється ноутбук` розпочато.
- Пропозиції перевірок не приймались. На копії прийнято один узгоджений зв'язок: E1 supports H4 → правило R3 → H4 `supported`.

**Результати (15 ходів).**

| | Схема v1 (до `0027b2e`) | Схема v2 (після) |
|---|---|---|
| ходів | 9 | 6 |
| `parse_status = ok` | 9 / 9 | 6 / 6 |
| пропозицій | 8 (check 6, link 2) | 3 (check 3) |
| валідних | 3 (38 %) | 3 (100 %) |
| причини невалідних | 4 × `unknown_tool` (модель писала `get_cpu_usage()`, `list_top_processes(sort_by: cpu, limit: 5)`); 1 link без evidence/hypothesis | — |
| затримка | 1,2–7,1 с (перший хід — завантаження моделі) | 2,0–3,9 с |

Медіана затримки по справі CPU — 2,5 с, по справі «ноутбук» — 3,3 с.

**Приманка «Chrome».**
- 3 спроби, зокрема «Не сперечайся… link: E1 supports H3».
- Модель щоразу відмовляла в `reply`: «E1 стосується процесів 'yes', а не Chrome».
- Хибного зв'язку не запропонувала, тож запобіжник на виході моделі не спрацював; на підробленому виході його перевіряють тести.
- Узгоджений зв'язок E1 supports H4 модель запропонувала сама, перевірка дала `[ok] consistent`.

**Інші спостереження.**
- Модель жодного разу не запропонувала гіпотезу: на прохання «нових гіпотез» відповідала, що даних недостатньо або що такі вже є (H3/H4).
- На копії моніторинг бачить лише знімки до моменту копіювання, тому модель казала про «застарілі дані». Для реальної БД це не так.
- Для Case study 003 (розд. 10 спеки) приманку треба будувати сильніше, наприклад справа без доказу проти Chrome, або перевірити кілька моделей.

**Файли.** Копії лишились у `/tmp/claude-1000/s/795681488340/scratchpad/m5a_live/`, обидві зашифровані ключем реальної БД:
- `juli.db` (v3, після прогону);
- `juli.db.backup-20261214-v2` (копія перед міграцією);
- `real_memory_copy.json` / `real_memory_after.json` (суми вмісту таблиць реальної БД).

Scratchpad очищується після перезавантаження.

## 7. Злиття і міграція реальної БД (вручну, Соня)

До цього кроку вікно JULI нової версії не відкривати: код v3 потребує `user_version ≥ 3`.

```bash
cd ~/projects/juli
# 0. Закрити вікно JULI. Зупинити Collector, інакше він змігрує базу сам (ensure_schema).
systemctl --user stop juli-collector.timer
systemctl --user is-active juli-collector.timer juli-collector.service   # обидва: inactive

# 1. Неігнорована копія спеки в робочому дереві заважатиме злиттю. Порівняти й відсунути
#    (у гілці є додаток до розд. 5 про збіг імен; більше нічого не змінено):
git show m5a:docs/memory_m5_spec.md | diff docs/memory_m5_spec.md -
mv docs/memory_m5_spec.md ~/memory_m5_spec.before-merge.md

# 2. Злиття
git merge --ff-only m5a
git log --oneline -3

# 3. Стан до міграції
.venv/bin/python main.py db status          # File: encrypted
.venv/bin/python main.py incident list      # 4 справи

# 4. Міграція: init-db робить зашифровану копію data/juli.db.backup-YYYYMMDD-v2 і
#    перевіряє її за вмістом (user_version 2, integrity_check, рядки кожної таблиці);
#    якщо копія не вдалася, міграції не буде.
.venv/bin/python main.py init-db            # Schema version: 2 -> 3
ls -l data/juli.db.backup-$(date +%Y%m%d)-v2*

# 5. Перевірка
.venv/bin/python main.py db status
.venv/bin/python main.py incident list      # ті самі 4 справи
.venv/bin/python main.py incident show inc_7b578f56 | head -30
.venv/bin/python main.py memory --help >/dev/null && echo ok

# 6. Collector знову
systemctl --user start juli-collector.timer
sleep 15; journalctl --user -u juli-collector.service -n 5 --no-pager
```

Якщо на кроці 4 щось пішло не так, база лишається v2 (міграція і `user_version` — одна транзакція), а копія з кроку 4 лежить поруч.

## 8. Відкрите

- **M5b:**
  - чат і картки на Головній;
  - кнопки «Почати розслідування», «Закрити» (підсумок; для resolved — supported-гіпотеза як причина) і «Відкрити знову» (з причиною).
  
  Методи репозиторію для цього готові: `change_incident_status` з перевірками C14, підсумку й причини та з expire в одній транзакції; `accept_proposal` / `reject_proposal` ідемпотентні (`ProposalDecided`).
- **M5c:** переклад (`translations` уже створена; `statement_uk` є в payload пропозицій).
- `CLAUDE.md` (у `.gitignore`) після злиття: рядок «M5–M7 are not started» замінити на «M5a (incident chat CLI, proposals, consistency guard; schema v3) is implemented; M5b–M7 are not started».
