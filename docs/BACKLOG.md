# JULI — backlog

Задачі, погоджені як потрібні, але ще не заплановані в окремий крок. Нові пункти додаються вгору.

## B2. Dashboard: читати лише вікно останніх даних

*Додано 08.12.2026 (контекст: `docs/collector_service_plan.md`).*

Зараз `app/dashboard.py` кожні 5 s читає останні `DASHBOARD_SNAPSHOT_LIMIT = 2000` рядків (`load_recent_snapshots`, це близько 5.5 год при інтервалі 10 s) і робить `count_snapshots()`, тобто `SELECT COUNT(*)` по всій таблиці. Після ввімкнення таймера таблиця росте на 8640 рядків на добу, тож `COUNT(*)` дорожчатиме.

Що зробити: вибирати дані за **часовим вікном** (`timestamp >= now - N`, з конфігурації `JULI_*`), а не за кількістю рядків. Замінити або прибрати повний `COUNT(*)`. Перевірити, чи вистачає індексу для `timestamp` (зараз вибірка йде за `id`). Додати тести.

## B1. `max_gap_seconds` з конфігурації замість хардкоду 15

*Додано 08.12.2026 (контекст: `docs/collector_service_plan.md`, розд. 2).*

`max_gap_seconds = 15.0` захардкоджено типовим аргументом у `app/monitoring/analysis_service.py` (`run_monitoring_cycle`, `analyze_system_history`) і `app/monitoring/temporal_analyzer.py`. Через це інтервал збору понад 15 s ламає temporal analysis: кожен проміжок стає `large_time_gap`.

Що зробити: виводити поріг з конфігурації, наприклад `1.5 × get_collector_interval_seconds()`, або окремою змінною `JULI_MAX_GAP_SECONDS` з таким типовим значенням. Поведінка за інтервалу 10 s має лишитися еквівалентною (поріг 15 s). Додати тести для інтервалів 10 і 60 s.
