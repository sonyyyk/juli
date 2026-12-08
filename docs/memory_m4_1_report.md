# Memory M4.1 — звіт: CPU процесів, observations з моніторингу, міркування в зв'язках

*08.12.2026. Закриває прогалини L1–L3 з живого тесту M3+M4 (`inc_166c221f`). План — `docs/memory_m4_1_plan.md`, погоджено 08.12.2026:*
- *Q2: `get_process_info` міряє CPU з інтервалом;*
- *Q3: reason зв'язку лишається в `memory_events`, без міграції;*
- *Q4: `--reason` обов'язковий;*
- *Q1, Q5, Q6 — як рекомендовано.*

## 1. Коротко

- **L1.** Новий read-інструмент `list_top_processes(sort_by=cpu|memory, limit=1..50)`:
  - CPU кожного процесу міряється за 1 s; шкала явна (100% = одне ядро);
  - summary доказу називає процеси, наприклад `Top 5 of 493 processes by CPU over 1.0 s (100% = one core): yes (pid 4242) 99.0%, …`.

  `get_process_info` теж міряє CPU за 1 s, бо раніше він **завжди** давав 0.0. Його summary тепер показує CPU.
- **L2.** Нова команда `incident observe <id> --snapshot latest|<id> | --anomalies [--dry-run]` переносить дані моніторингу в інцидент як observations (`source_type = snapshot`):
  - ініціює `user`, записує `rule`, усі записи — в одній транзакції;
  - повтори пропускаються;
  - на гіпотези це не впливає.
- **L3.** `incident link` вимагає `--reason` (без нього — код 2, порожній — код 1), як і `link refute`. Reason зберігається в `memory_events` і показується як `why:` у виводі `link` та в `incident show`, разом із причиною відкликання. Для старих зв'язків показується `why: none recorded`.
- Схема, правила M4, LLM, AgentCore і monitoring не змінювались. Monitoring лише читається.
- `pytest -q` → **707 passed, 47 subtests passed** (28 файлів; було 665). `git diff --check` — чисто.

## 2. Файли

| Файл | Що |
|---|---|
| `app/tools/processes/list_top_processes.py` (новий) | інструмент |
| `app/tools/processes/get_process_info.py` | CPU за 1 s **поза** `oneshot()` (кеш `oneshot` дав би той самий 0); `cpu_percent_interval_seconds`, `cpu_percent_scale` |
| `app/tools/registry.py` | реєстрація (8 інструментів); `choices`, `minimum`, `maximum` у метаданих |
| `app/memory/diagnostics.py` | перевірка `choices` і меж параметрів |
| `app/memory/evidence_summary.py` | форматер `list_top_processes`; CPU у `get_process_info` |
| `app/memory/monitoring_import.py` (новий) | `from_snapshot`, `from_anomalies` |
| `app/memory/repository.py` | `add_observations` (одна транзакція, лише `investigating`), `get_snapshot`, `find_snapshot_id`, `relation_reasons` |
| `app/memory/incident_cli.py` | `observe`; обов'язковий `--reason` у `link`; `why:` |
| тести | `test_tools.py` (+13), `test_memory_diagnostics.py` (+7), `test_monitoring_import.py` (новий, 14), `test_incident_cli.py` (+8; 3 тести M4 оновлено) |
| `README.md`, `AGENTS.md` | інструмент, команда `observe`, `--reason` |

## 3. Деталі

### L1

- **`list_top_processes`.** Алгоритм: перший замір `cpu_percent` для всіх процесів, пауза 1.0 s, другий замір разом з `name`, `status` і `rss` (в `oneshot`). Далі сортування; невідоме значення CPU — останнім, `None`, ніколи не 0.
  - Процеси, що зникли за паузу, пропускаються. Недоступні рахуються в `inaccessible_count`, статус тоді `partial`.
  - Неправильний `sort_by` чи `limit` дає `error` з `INVALID_PARAMETER`, без паузи. Через `check` такі параметри відсікає ще валідація метаданих.
- **`get_process_info`:** виклик тепер триває приблизно 1 s. Якщо процес зник за цю секунду — `PROCESS_NOT_FOUND`.

### L2

- **`--snapshot`:** CPU, memory і disk; statement на кшталт `cpu usage 97.2% (snapshot 1446)`; `observed_at` — час snapshot.
  - `freshness`: `fresh`, якщо вік не більший за 3 × інтервал Collector (як у monitoring), інакше `stale`.
- **`--anomalies`:** `run_monitoring_cycle()`, вікно recent:
  - кожна persistent series — один observation;
  - для кожної метрики — остання threshold-аномалія.

  Аномалії мають лише `timestamp`, тож id snapshot шукається за ним; якщо не знайдено — пропуск із попередженням у stderr. Якщо monitoring повертає `no_data`, команда завершується кодом 1 і нічого не пише.
- **Дублікат** — той самий `source_ref` і `statement` у цьому інциденті.
- PSI не імпортується: немає збереженого snapshot, на який можна послатися.

### L3

- `repository.relation_reasons(ids)` читає з журналу причину `linked` і причину відкликання (`status_changed → refuted`). Memory Map зможе читати ці дані звідти ж.

## 4. Ручна перевірка (копія реальної БД, справжні інструменти)

| Крок | Результат |
|---|---|
| `observe --snapshot latest` | 3 observations `fresh`, snapshot 1542 |
| `observe --anomalies --dry-run` | 2 observations з **твого живого тесту**: серія `cpu usage above 90.0% for 17 snapshots from 12:32:56 to 12:35:52 (max 100.0%)` і остання аномалія 100.0%. Обидві `stale`, бо тест закінчився кілька хвилин тому |
| `check list_top_processes --param limit=5 --hypothesis …` | `Top 5 of 453 processes by CPU over 1.0 s …: claude (pid 7317) 6.8%, …`; гіпотеза `testing` |
| `link … supports …` без `--reason` | код 2 з поясненням |
| `link … --reason "…"` | `why:` у виводі; гіпотеза `supported` |
| `check get_process_info --param pid=1` | `Process 1 (systemd): sleeping, CPU 0.0% over 1.0 s, RSS 14.90 MiB` — тепер це виміряний нуль |
| `show` | observations, гіпотеза, `why:`, перевірка |

Таблиці пам'яті реальної `data/juli.db` до і після збігаються за вмістом.

**Спостереження з ручної перевірки (не баг, а межа моделі).** Гіпотеза «Chrome uses the most CPU» стала `supported`, хоча доказ показує першим `claude`. Правила довіряють напряму зв'язку, який ставить людина. Саме тому reason тепер обов'язковий: помилкове судження видно в `why:`, і його можна відкликати через `link refute`.

## 5. Зміни в наявних тестах

- 3 тести M4 викликали `link` без `--reason`; тепер reason передається.
- Перевірку «refute без reason → код 1» замінено на «→ код 2» (argparse), а порожній reason і далі дає код 1.
- `test_get_process_info_success_shape` підміняє `time.sleep`.

## 6. Тести (нові, 42)

- **Інструменти (13):**
  - `get_process_info`: порядок «замір → sleep(1.0) → замір», значення 99.5, а не 0; процес зник під час паузи;
  - `list_top_processes`: сортування за CPU, рівно одна пауза, два заміри на процес; сортування за пам'яттю; зниклі процеси й лічильник недоступних; NaN дає `None` і стоїть останнім; 5 неправильних параметрів без паузи; метадані; smoke на цій системі.
- **Валідація і summary (7):** `choices`, `minimum` / `maximum`, параметри можна пропустити; top-5 CPU, пам'ять і `unknown`; CPU у `get_process_info`.
- **Імпорт (14):**
  - snapshot: поля, `fresh` / `stale`, id, неправильні посилання без записів, дублікати, `--dry-run`, лише `investigating`;
  - anomalies: серії й остання аномалія на метрику, дедуплікація, пропуск із попередженням, `no_data`, порожньо;
  - на гіпотези не впливає; без LLM.
- **CLI (8):** `observe --snapshot` з `--dry-run`, повтором і `show`; `observe --anomalies`; рівно одне джерело; помилки дають код 1; `why:` і `none recorded`; **наскрізний сценарій, як у живому тесті** (observe → check `list_top_processes` → link з reason → show: `yes` `supported`, `ollama` `refuted`).

## 7. Що далі

- Повторити живий тест з `list_top_processes` і `observe` (інструкція — у відповіді в чаті, 08.12.2026).
- M5 — Incident Chat. Backlog: B1–B4.
