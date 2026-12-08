# План: постійний збір snapshots через systemd `--user` таймер

*08.12.2026. План погоджено 08.12.2026: інтервал 10 s, linger не вмикати, таймер (не `Type=simple`-сервіс). Задачі про `max_gap_seconds` і вікно даних dashboard — у `docs/BACKLOG.md`.*

## 1. Навіщо

Останній snapshot у `data/juli.db` — 03.11.2026. Collector запускається тільки вручну (`main.py collect`), тому даних за місяць немає. Для експериментів з пам'яттю (після M7) і для `analyze` / `chat` потрібен збір у фоні, щоб термінал не був відкритий.

## 2. Що є зараз (перевірено в коді)

- `main.py collect [--interval N]` запускає нескінченний цикл `run_collector()` (`app/core/collector.py`). Цикл складається з вимірювання, `INSERT` і `sleep(N)`. Типовий інтервал — 10 s (`JULI_COLLECTOR_INTERVAL_SECONDS`).
- `get_cpu_usage()` блокується на 1 s (`psutil.cpu_percent(interval=1)`), тож реальний період циклу близько 11 s.
- **Аналіз прив'язаний до інтервалу 10 s.** `max_gap_seconds = 15.0` захардкоджено в `analysis_service.py` і `temporal_analyzer.py`, а `stale_after = 3 × interval`. Якщо збирати раз на 60 s, кожен проміжок перевищить 15 s і стане `large_time_gap`, а персистентні серії розірвуться. Отже, **інтервал більший за 15 s без зміни аналізу ламає temporal analysis**.
- systemd 255, user-менеджер працює, `Linger=no`. Значить, user-юніти працюють лише поки ти залогінена. Під час suspend збору немає. Такі прогалини — реальні, і аналіз чесно позначить їх як `large_time_gap`; метрики за цей час не вигадуються.

## 3. Рішення

### 3.1. Інтервал — **10 s** (рекомендовано)

- Збігається з наявними 1393 snapshots і з `max_gap_seconds = 15`. Monitoring змінювати не треба.
- Обсяг: 8640 рядків на добу. Таблиця `system_snapshots` займає близько 100 байт на рядок, тобто приблизно 0.9 МБ на добу, або 25–30 МБ на місяць. На диску вільно 37 ГБ, тож це прийнятно.
- Альтернатива — 30 або 60 s. Тоді `max_gap_seconds` треба виводити з інтервалу (наприклад, `1.5 × interval`). Це зміна логіки monitoring, окреме завдання.

### 3.2. Мінімальна зміна коду: `main.py collect --once`

Таймеру потрібна команда, яка робить **один** snapshot і завершується, а зараз `collect` — нескінченний цикл.

- `collect --once` викликає один `collect_system_snapshot()`, після чого процес завершується.
- Код виходу: `0` — snapshot записано. `1` — вимірювання пропущене (`RuntimeError` / `ValueError`) або помилка БД, і текст потрапляє в stderr. У `systemctl --user status` такий запуск буде позначено як `failed`, але таймер спрацює знову через 10 s.
- `--once` разом з `--interval` — помилка argparse.
- Тести: успішний запуск дає 1 рядок і код 0; невдале вимірювання — 0 рядків і код 1; функція `run_collector` не викликається. Тести працюють на тимчасовій БД з підміненим вимірюванням.

### 3.3. Юніти (шаблони в репозиторії: `deploy/systemd/`)

`juli-collector.service`:

```ini
[Unit]
Description=JULI snapshot Collector (one snapshot)

[Service]
Type=oneshot
WorkingDirectory=%h/projects/juli
ExecStart=%h/projects/juli/.venv/bin/python main.py collect --once
Nice=10
# A single run is bounded: 1 s CPU sampling + one INSERT.
TimeoutStartSec=30
```

`juli-collector.timer`:

```ini
[Unit]
Description=Run the JULI Collector every 10 seconds

[Timer]
OnActiveSec=10s
OnUnitActiveSec=10s
AccuracySec=1s

[Install]
WantedBy=timers.target
```

- `AccuracySec=1s` обов'язковий: типова точність — 1 хв, і без цього параметра systemd згрупував би запуски.
- `OnUnitActiveSec` рахує від старту попереднього запуску, тож період дорівнює 10 s. Це навіть точніше, ніж зараз (близько 11 s).
- Шлях `%h` — домашній каталог, тому в шаблонах немає імені користувача.

### 3.4. Встановлення, вмикання, вимикання (після «ок»)

```bash
# встановити (копія шаблонів)
mkdir -p ~/.config/systemd/user
cp deploy/systemd/juli-collector.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload

# перевірити один запуск вручну
systemctl --user start juli-collector.service
systemctl --user status juli-collector.service

# увімкнути постійний збір (і після наступного входу)
systemctl --user enable --now juli-collector.timer
systemctl --user list-timers juli-collector.timer

# пауза / вимкнути
systemctl --user stop juli-collector.timer              # до наступного входу
systemctl --user disable --now juli-collector.timer     # повністю

# прибрати
rm ~/.config/systemd/user/juli-collector.{service,timer}
systemctl --user daemon-reload
```

Ручний `main.py collect` під час роботи таймера запускати не варто: snapshots записувались би двічі.

### 3.5. Логи

- stdout і stderr кожного запуску пишуться в журнал користувача:
  - `journalctl --user -u juli-collector.service -f` — стежити наживо;
  - `journalctl --user -u juli-collector.service --since today -p warning` — лише пропуски й помилки.
- Кожен успішний запуск дає рядок `[ts] CPU: … | RAM: … | Disk: …`, тобто 8640 рядків (близько 1 МБ) на добу. journald сам ротує журнал.
- Факт збору перевіряється так: `main.py analyze` (рядок `Data freshness: fresh`) або `SELECT MAX(timestamp) FROM system_snapshots`.

## 4. Ризики

| Ризик | Як враховано |
|---|---|
| Одночасний запис Collector, `incident …` і chat | SQLite чекає на блокування 5 s, а запис snapshot триває мілісекунди. Помилка БД дає код 1, наступний запуск відбудеться через 10 s |
| Немає збору після виходу з сесії або під час suspend | Прийнятно; прогалини видно в аналізі (`large_time_gap`) |
| Ріст БД | Близько 30 МБ на місяць; очищення старих snapshots — окреме рішення, не зараз |
| Міграція схеми запуском таймера | `collect --once` викликає `ensure_schema()`, як і зараз. Схема вже v2, тож міграції не буде |

## 5. Питання до тебе

1. Інтервал 10 s — гаразд? (Рекомендую. 60 s можливий лише після окремої зміни `max_gap_seconds`.)
2. Чи вмикати `loginctl enable-linger`, щоб збір ішов і без входу в сесію? Рекомендую **ні**: на ноутбуці достатньо збору під час сесії.
3. Альтернатива таймеру — `Type=simple`-сервіс з наявним циклом `main.py collect` і `Restart=on-failure`. Код тоді не змінюється, але це один довгоживучий процес замість таймера. Я пропоную таймер, як ти просила.
