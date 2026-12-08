# Collector як systemd user timer — звіт

*08.12.2026. План — `docs/collector_service_plan.md` (погоджено 08.12.2026: інтервал 10 s, linger не вмикати).*

## 1. Коротко

- `main.py collect --once` робить один snapshot і завершується. Код `0` — snapshot записано; код `1` — вимірювання пропущене або помилка БД, причина в stderr, без traceback.
- `deploy/systemd/juli-collector.service` (`Type=oneshot`) і `juli-collector.timer` запускають збір кожні 10 s, `AccuracySec=1s`. Шляхи задано через `%h`, тому в шаблонах немає імені користувача.
- Юніти **скопійовано** в `~/.config/systemd/user/` і виконано `daemon-reload`. **Таймер не ввімкнено**, це робиш ти (розд. 3). Linger не ввімкнено.
- `pytest -q` → **537 passed, 47 subtests passed**. Це на 5 тестів більше, ніж було.
- Monitoring, схема і `data/juli.db` не змінювались: sha256 бази до і після тестів однаковий.

## 2. Що змінено

| Файл | Що |
|---|---|
| `main.py` | `collect --once`. Прапорці `--once` і `--interval` взаємовиключні (код 2). `--once` не читає `JULI_COLLECTOR_INTERVAL_SECONDS` |
| `deploy/systemd/juli-collector.service`, `.timer` | нові |
| `tests/test_main.py` | 5 тестів: один snapshot і `run_collector` не викликано; невдале вимірювання дає код 1 і БД навіть не створюється; значення поза 0–100 дає код 1; некоректна змінна інтервалу не заважає `--once`; `--once --interval` дає код 2 |
| `README.md`, `AGENTS.md` | команда `--once`, розділ «Background collection» |
| `docs/BACKLOG.md` | B1 (`max_gap_seconds` з конфігурації), B2 (вікно даних dashboard) — закомічено раніше, `940f9df` |

`--once` викликає `collect_system_snapshot()` без попереднього `ensure_schema()`. Схему ця функція застосовує сама і лише після успішного вимірювання, тож невдалий запуск не створює БД, як і раніше.

## 3. Як користуватися

```bash
# увімкнути (і автоматично після кожного входу в сесію)
systemctl --user enable --now juli-collector.timer

# пауза до наступного входу / повністю вимкнути
systemctl --user stop juli-collector.timer
systemctl --user disable --now juli-collector.timer

# стан
systemctl --user list-timers juli-collector.timer      # NEXT / LAST
systemctl --user status juli-collector.service         # результат останнього запуску

# логи
journalctl --user -u juli-collector.service -f                     # наживо
journalctl --user -u juli-collector.service --since today -p warning   # лише пропуски й помилки
```

Як переконатися, що таймер пише в базу:

```bash
.venv/bin/python main.py analyze | head -2     # "Data freshness: fresh (latest ..., age N s)", N < 30
sqlite3 -readonly data/juli.db "SELECT COUNT(*), MAX(timestamp) FROM system_snapshots;"
# повтори через хвилину: COUNT має зрости приблизно на 6
```

Якщо `sqlite3` не встановлено, те саме робить Python:
`.venv/bin/python -c "import sqlite3;print(sqlite3.connect('file:data/juli.db?mode=ro',uri=True).execute('SELECT COUNT(*),MAX(timestamp) FROM system_snapshots').fetchone())"`.

Поки таймер активний, `main.py collect` вручну не запускай: snapshots записувались би двічі.

Якщо зміниш шаблони в `deploy/systemd/`, скопіюй їх повторно і виконай `systemctl --user daemon-reload`.

Видалення:

```bash
systemctl --user disable --now juli-collector.timer
rm ~/.config/systemd/user/juli-collector.{service,timer}
systemctl --user daemon-reload
```

## 4. Перевірки

- `systemd-analyze --user verify` для обох юнітів пройшов без зауважень.
- Димовий тест під user-менеджером systemd: `systemd-run --user --wait` з тими самими `WorkingDirectory` і `ExecStart`, але з `JULI_DB_PATH` на тимчасову БД у scratchpad.
  - Результат: `success`, тривалість 1.115 s, CPU 111 ms.
  - У журналі з'явився рядок `[2026-12-08T12:11:32…] CPU: 4.9% | RAM: 37.0% | Disk: 55.4%`, у тимчасовій БД — 1 рядок.
  - **Реальну `data/juli.db` таймером я не запускала:** перший запис туди буде після твого `enable --now`.
- `systemctl --user list-unit-files 'juli-*'`: service — `static`, timer — `disabled`, тобто встановлено, але не ввімкнено.

## 5. Обмеження

- Збір іде лише під час сесії, без linger. Прогалини після виходу або suspend `analyze` позначає як `large_time_gap`.
- Інтервал не можна підняти вище 15 s без задачі B1.
- Обсяг: 8640 рядків на добу, приблизно 0.9 МБ; у журнал — 8640 коротких рядків на добу.
