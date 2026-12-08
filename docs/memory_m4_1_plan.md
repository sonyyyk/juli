# Memory M4.1 — план: CPU процесів, observations з моніторингу, міркування в зв'язках

*08.12.2026. Закриває прогалини L1–L3 з живого тесту M3+M4 (інцидент `inc_166c221f`, `docs/BACKLOG.md`). План погоджено 08.12.2026 (рішення — розд. 7). Пункти, що зачіпають схему або специфікацію, позначено ⚠️.*

## 0. Що показав живий тест (перевірено в БД, лише читання)

- 2 гіпотези: `yes` → `supported`, Ollama → `refuted`. Обидва зв'язки йдуть від **одного** доказу «493 processes listed». Обидва без reason.
- Observations — 0, хоча `analyze` бачив аномалії.
- У `resolution_summary` ти сама записала: «list_processes reports no per-process CPU».

Висновок: правила M4 відпрацювали правильно, але **доказ не містив того, що бачила людина**, а міркування не збереглося. M4.1 — про якість доказів і провенанс, а не про правила.

## 1. L1 — CPU на процес

### 1.1. Новий read-інструмент `list_top_processes` (рекомендовано)

```
list_top_processes(sort_by="cpu", limit=10)
```

| Параметр | Тип | Типово | Обмеження |
|---|---|---|---|
| `sort_by` | string, `cpu` \| `memory` | `cpu` | інше значення — помилка валідації |
| `limit` | integer | 10 | 1–50 |

Алгоритм (детермінований, лише читання):
1. `psutil.process_iter()`: для кожного процесу викликається `cpu_percent(None)` (перший замір).
2. Пауза рівно **1.0 s** — як у `get_cpu_usage`.
3. Повторний `cpu_percent(None)` дає CPU за цю секунду.
4. Процеси, що зникли за цей час, пропускаються. Процеси без доступу (`AccessDenied`) рахуються в `inaccessible_count`, без вигаданих значень.

Дані:

```json
{
  "sort_by": "cpu", "limit": 10, "interval_seconds": 1.0,
  "cpu_count": 20, "cpu_percent_scale": "percent of one CPU core (100 = one full core)",
  "process_count": 493, "inaccessible_count": 0,
  "processes": [{"pid": 4242, "name": "yes", "status": "running",
                 "cpu_percent": 99.0, "memory_rss_bytes": 1835008}]
}
```

- Статус `partial`, якщо є недоступні процеси (як у `list_processes`).
- `cpu_percent` у psutil може перевищувати 100 на багатоядерній системі, тому шкала записана явно.
- Summary доказу (новий форматер): `Top 5 of 493 processes by CPU over 1.0 s (100% = one core): yes (pid 4242) 99.0%, yes (pid 4243) 98.7%, …`. Для `sort_by=memory` — RSS у MiB.

**Чому окремий інструмент, а не поле в `list_processes`:**
- `list_processes` лишається швидким, без паузи в 1 s;
- його payload і M3-тести не змінюються;
- top-N дає короткий доказ, який **називає винуватця**, — саме цього бракувало в живому тесті.

Альтернатива — додати `cpu_percent` у `list_processes`. Тоді кожен виклик триватиме 1 s, payload зросте приблизно на 20 байт на процес (≈ 10 КБ), а summary все одно лишиться «N processes listed».

### 1.2. `get_process_info.cpu_percent` завжди 0.0 ⚠️

Зараз це перший виклик `cpu_percent(interval=None)` у psutil, тож він завжди повертає 0.0. Значення **вводить в оману**: «процес не навантажує CPU», навіть коли це не так. Пропоную вимірювати за `interval=1.0` і додати `cpu_percent_interval_seconds: 1.0`. Виклик стане на 1 s довшим. Альтернатива — прибрати поле.

### 1.3. Валідація параметрів

`validate_parameters` (M3) зараз знає лише `integer` / `string`. Додаю до метаданих необов'язкові `choices`, `minimum` і `maximum`. Типові значення бере сам інструмент (параметр необов'язковий). `--param sort_by=memory --param limit=5` працює через `check`.

## 2. L2 — observations з моніторингу

Нова команда (дозволена лише в `investigating`, як `check`):

```
main.py incident observe <id> --snapshot latest|<snapshot_id>
main.py incident observe <id> --anomalies [--dry-run]
```

### 2.1. `--snapshot`

Створює 3 observations: CPU, memory, disk з одного snapshot.

| Поле | Значення |
|---|---|
| `kind` | `metric` |
| `statement` | `cpu usage 97.2% (snapshot 1446)` (англійською, C12) |
| `resource`, `metric`, `value`, `unit` | `cpu`, `usage_percent`, `97.2`, `%` |
| `observed_at` | `timestamp` snapshot (час виміру, а не запису) |
| `freshness` | `fresh`, якщо вік < 3 × інтервал Collector (як у monitoring), інакше `stale` |
| `source_type`, `source_ref` | `snapshot`, id snapshot (існування вже перевіряє `_require_snapshot`) |

### 2.2. `--anomalies`

Запускає `run_monitoring_cycle()`. LLM тут немає: модуль monitoring і зараз детермінований. Беруться дані **вікна recent**:

- **кожна persistent series** стає одним observation: `cpu_usage above 85.0% for 12 snapshots from … to … (max 99.1%)`, `value = max_value`, `observed_at = end`, `source_ref` — snapshot з `timestamp = end`;
- **остання threshold-аномалія кожної метрики** стає одним observation: `cpu_usage 97.2% exceeded threshold 85.0%`, `source_ref` — snapshot з цим `timestamp`.

Так кількість обмежена: не більше «серій + 3 метрики», а не сотні аномалій. Повтор (та сама метрика і той самий snapshot вже є в цьому інциденті) пропускається. `--dry-run` лише друкує, що буде додано. Аномалії несуть `timestamp`, а не id snapshot, тому id шукається запитом `WHERE timestamp = ?`; якщо не знайдено — пропуск із попередженням.

`freshness` — зі стану monitoring (`fresh` / `stale`). Якщо monitoring повертає `no_data`, команда нічого не пише і завершується кодом 1.

### 2.3. Хто записує

Користувач ініціює команду, а записує `actor = rule` (детерміноване перенесення з monitoring), з reason `imported by the user from monitoring (recent window)` / `… from snapshot N`. Це узгоджено з C8 і з M3 (`check`: ініціює user, пише rule).

### 2.4. Межі

- Observations **не стають evidence автоматично** і на правила M4 не впливають.
  - За інв. 4 `supported` ставить лише evidence з `tool_result`, тож snapshot / observation як `supports` гіпотезу не підтвердили б.
  - Вони — контекст симптому, видимий у `show`, і майбутні входи для M5 / M7 (retrieval за `symptom_signature`).
- PSI-observations (`source_type = psi`) не входять: PSI зараз читається наживо й не зберігається в snapshots, тож на нього немає `source_ref`. Це окрема задача.

## 3. L3 — міркування людини в зв'язку

Що є зараз: `incident link … --reason` існує, але він **необов'язковий**, зберігається в `memory_events` (подія `linked`), а в `show` і у виводі `link` не показується. У живому тесті reason порожній.

Пропозиція:

1. **`--reason` обов'язковий** для `link <ev> supports|contradicts <hyp>`, як уже для `link refute`. Порожній — код 1. Причина: зв'язок — це судження людини, а summary доказу загальний. Наприклад: `20 'yes' processes in status running, Ollama sleeping`.
2. **Зберігати — в `memory_events`** (як зараз, без зміни схеми). Repository отримує метод `relation_reasons(relation_ids)`, а `show` і `link` його показують:

```
    supports     ev_…  fresh  Top 5 of 493 processes by CPU …  [rel_… asserted by user]
                 why: 20 'yes' processes in status running; Ollama is sleeping
    contradicts  ev_…  …  [rel_… refuted by user]
                 why: …   refuted: Measured the wrong disk
```

   Для старих зв'язків без reason виводиться `why: none recorded`.

3. ⚠️ **Альтернатива «зберігати в relation»** — нова колонка `memory_relations.reason`. Це **зміна схеми**: міграція v2 → v3 з автоматичною резервною копією (C5) і зміна специфікації розд. 2.7. Я її **не рекомендую**:
   - reason уже зберігається в журналі (принцип 6 «історія не губиться»);
   - журнал зберігає й reason відкликання, а колонка тримала б лише одну причину;
   - міграція реальної БД заради дублювання не виправдана.

   Якщо все ж хочеш колонку — зроблю міграцію з бекапом і перевіркою на копії, як для v2.

## 4. Файли

| Файл | Зміна |
|---|---|
| `app/tools/processes/list_top_processes.py` | новий інструмент |
| `app/tools/processes/get_process_info.py` | `cpu_percent` за 1 s (Q2) |
| `app/tools/registry.py` | реєстрація + метадані (`choices`, `minimum`, `maximum`) |
| `app/memory/diagnostics.py` | валідація `choices` / меж |
| `app/memory/evidence_summary.py` | форматер `list_top_processes` |
| `app/memory/monitoring_import.py` (новий) | snapshot / аномалії → observations (без LLM) |
| `app/memory/repository.py` | `relation_reasons()`; пошук snapshot за timestamp |
| `app/memory/incident_cli.py` | `observe`; `--reason` обов'язковий у `link`; `why:` у `show` і `link` |
| тести | `test_tools.py`, `test_memory_diagnostics.py`, новий `test_monitoring_import.py`, `test_incident_cli.py`, `test_memory_m4.py` |
| `README.md`, `AGENTS.md`, `docs/memory_m4_1_report.md` | після реалізації |

Не змінюються: LLM, AgentCore, правила M4, monitoring (лише читається), схема (якщо Q3 — як рекомендовано).

## 5. Тести

- **`list_top_processes`** (psutil підмінено):
  - сортування за CPU і пам'яттю, `limit`;
  - два заміри з паузою (підмінений `sleep` викликано рівно раз із 1.0);
  - зниклий процес пропущено, `AccessDenied` дає `partial` і лічильник;
  - не-числовий / `None` CPU не стає 0;
  - метадані `operation: read`.
  - Smoke на справжній системі: `limit=3`, статус `success` / `partial`.
- **`get_process_info`:** `cpu_percent` з інтервалом 1 s (підмінений).
- **Валідація:** `sort_by=disk` → помилка; `limit=0` / `51` → помилка; типові значення працюють без параметрів.
- **Summary:** `Top N of M … (100% = one core): …`; відсутні значення дають `unknown`.
- **`observe --snapshot`:**
  - 3 observations з правильними полями;
  - `latest`;
  - неіснуючий snapshot → код 1 без записів;
  - `stale` для старого snapshot;
  - кирилиці в `statement` немає.
- **`observe --anomalies`** (monitoring підмінено детермінованим результатом):
  - серії й остання аномалія на метрику;
  - дедуплікація при повторному запуску;
  - `--dry-run` нічого не пише;
  - `no_data` → код 1;
  - timestamp без snapshot → пропуск із попередженням;
  - `actor = rule`, reason з `imported by the user`;
  - не `investigating` → код 1;
  - без LLM / AgentCore.
- **`link`:**
  - без `--reason` → код 2 (argparse), порожній → код 1, жодних записів;
  - `show` показує `why:` і причину відкликання; старий зв'язок — `why: none recorded`.
- **Наскрізний сценарій, як у живому тесті** (усе підмінено): `observe --anomalies` → `check list_top_processes --hypothesis` → `link … --reason …` → `show`. Summary називає процес, `why:` видно, observations є.
- Повний `pytest -q`, `git diff --check`, ручна перевірка на копії БД.

## 6. Питання

| # | Питання | Рекомендація |
|---|---|---|
| Q1 | L1: окремий `list_top_processes` чи `cpu_percent` у `list_processes`? | **окремий інструмент** (розд. 1.1) |
| Q2 ⚠️ | `get_process_info.cpu_percent` (зараз завжди 0.0): міряти за 1 s чи прибрати? | **міряти за 1 s**, явно вказати інтервал |
| Q3 ⚠️ | L3: reason у `memory_events` (без зміни схеми) чи нова колонка `memory_relations.reason` (міграція v3)? | **у `memory_events`**, показувати в `show` / `link` |
| Q4 | L3: `--reason` у `link` зробити обов'язковим? | **так** |
| Q5 | L2: з `--anomalies` брати серії + останню аномалію на метрику (вікно recent)? | **так**; усі аномалії — забагато рядків |
| Q6 | L2: observations не стають evidence автоматично й не впливають на правила? | **так** (інв. 4: `supported` лише від tool evidence) |

## 7. Рішення (08.12.2026)

- Q2: `get_process_info` міряє CPU з інтервалом; поле не прибирається («нуль, що бреше, гірший за відсутнє поле»).
- Q3: reason зв'язку лишається в `memory_events`, без міграції; майбутня Memory Map читатиме його звідти.
- Q4 (L3): `--reason` для `incident link` обов'язковий, як для `link refute`; `why:` у `show` і у виводі `link`.
- Q1, Q5, Q6 — як рекомендовано.
