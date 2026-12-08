# Десктопна програма JULI — звіт

*08.12.2026. План — `docs/desktop_app_plan.md` (погоджено 08.12.2026): Q1 — Qt / PySide6; Q2–Q6 — як рекомендовано. Список пакетів погоджено окремо перед встановленням. Іконка тимчасова; фінальну SVG користувачка передасть окремо, і її можна замінити одним файлом.*

## 1. Коротко

- **`python -m app.desktop`** — нативне вікно **«JULI»** (pywebview 6.2.1, бекенд Qt / PySide6 6.12.0):
  - спершу сторінка «JULI запускається…», потім dashboard;
  - dashboard працює фоновим процесом на **127.0.0.1** на вільному порту;
  - **закриття вікна зупиняє dashboard** разом з усіма дочірніми процесами; так само Ctrl+C і `kill`;
  - одночасно працює **лише одна копія**.
- **Ярлик у меню Ubuntu:** `~/.local/share/applications/juli.desktop`, без sudo. Встановлено скриптом `deploy/desktop/install.sh`.
- **Іконка — один файл `assets/icons/juli.svg`.** Ярлик посилається на нього абсолютним шляхом, вікно бере його при старті.
- **UI відокремлено від ядра:**
  - `server.py` не імпортує GUI;
  - `webview` імпортує лише `shell_webview.py`;
  - логіку відображення Memory Map винесено зі Streamlit-сторінки в `app/memory/map/views.py`, без жодного UI-тулкіта.
- **Встановлено в `.venv`** (погоджений список): 10 пакетів, **+679 МБ** (venv 466 → 1145 МБ). Системні пакети, apt і sudo не використовувались.
- `pytest -q` → **769 passed, 47 subtests passed** (34 файли; було 746). `git diff --check` — чисто.

## 2. Встановлені пакети (`requirements-desktop.txt`)

| Пакет | Версія | Вийшов | Ліцензія |
|---|---|---|---|
| pywebview[pyside6] | 6.2.1 | 15.04.2026 | BSD-3 |
| PySide6, PySide6_Essentials, PySide6_Addons, shiboken6 | 6.12.0 | 08.10.2026 | LGPL-3 / GPL-2 |
| PySide6_WebEngine, PySide6_Pdf | 6.12.0.140 | 08.10.2026 | LGPL-3 / GPL-2 |
| QtPy | 2.4.3 | 11.02.2025 | MIT |
| bottle | 0.13.4 | 15.06.2025 | MIT |
| proxy_tools | 0.1.0 (sdist) | 05.05.2014 | MIT |

Найновіші `PySide6 6.12.1` і `bottle 0.13.5` вийшли менше двох тижнів тому, тому взято попередні версії.

## 3. Файли

| Файл | Що |
|---|---|
| `app/desktop/server.py` | `DashboardServer`: вільний порт на 127.0.0.1; Streamlit з `--server.headless`, `--client.toolbarMode minimal` (без «Deploy»); власна група процесів; очікування `/_stcore/health`; `stop()` — SIGTERM групі, через 5 s SIGKILL, ідемпотентний, через `atexit`; обробники SIGINT / SIGTERM / SIGHUP; лог `~/.local/state/juli/desktop.log` з ротацією |
| `app/desktop/shell_webview.py` | вікно «JULI» 1400×900 (мінімум 900×600); стартова сторінка й сторінка помилки (з екранованим хвостом лога); `closed` → `stop()`; `QGuiApplication.setDesktopFileName("juli")` до створення Qt-застосунку, щоб док на Wayland зіставляв вікно з ярликом |
| `app/desktop/__main__.py` | lock одного екземпляра (`flock` у `$XDG_RUNTIME_DIR`); друга спроба — «JULI is already open», сповіщення `notify-send`, код 1 |
| `app/memory/map/views.py` | рядки таблиць, підписи й заголовки Memory Map без Streamlit / pandas / Qt |
| `app/pages/memory.py` | лише показує результат `views.py` (поведінка та сама — 8 тестів AppTest без змін) |
| `assets/icons/juli.svg` | **тимчасова** іконка (ромашка на бірюзовому тлі) |
| `deploy/desktop/juli.desktop.in`, `install.sh`, `uninstall.sh` | ярлик (`Icon=<проєкт>/assets/icons/juli.svg`, `StartupWMClass=juli`), встановлення / видалення для користувача |
| `requirements-desktop.txt` | закріплені версії |
| `tests/test_desktop_server.py` (11), `test_desktop_shell.py` (9), `test_memory_map_views.py` (5) | нові |

## 4. Заміна іконки одним файлом

Поклади фінальну іконку на місце `assets/icons/juli.svg` (ім'я те саме).
- **Вікно** бере новий файл при наступному запуску програми.
- **Меню** оновлюється після повторного входу в сесію. Щоб не чекати, запусти `deploy/desktop/install.sh` ще раз.
- Код і ярлик змінювати не треба: обидва посилаються лише на цей шлях.

## 5. Перевірки

- **Без вікна** (`QT_QPA_PLATFORM=offscreen`, копія БД):
  - старт → health `ok` на випадковому порту, слухає лише 127.0.0.1;
  - друга копія → «JULI is already open», код 1;
  - `SIGTERM` → порт закрито, процесів Streamlit програми не лишилось.
- **Справжня сесія Wayland** (копія БД, вікно на екрані приблизно 10 s): вікно відкрилось, dashboard завантажився всередині (у виводі видно попередження JS від чартів Altair на сторінці dashboard — сторінка рендерилась). Після `SIGTERM` порт закрито, жодного процесу не лишилось.
- **Ярлик:** `install.sh` пройшов `desktop-file-validate`; `~/.local/share/applications/juli.desktop` встановлено.
- **Що не перевірено автоматично:**
  - закриття **кнопкою вікна** — у тестах ця подія підставна, у системі її перевіриш сама;
  - вигляд іконки в доці — залежить від GNOME.
- Твій окремий dashboard (порт 8501, запущений о 13:38) я не чіпала.

## 6. Тести (нові, 25)

- **Сервер** (підставний «dashboard» — HTTP-сервер з `/_stcore/health`, що запускає дочірній процес):
  - URL лише на 127.0.0.1, після health;
  - `stop()` прибирає лідера і дочірній процес; ідемпотентний;
  - таймаут → помилка з хвостом лога, процеси прибрано;
  - падіння → код виходу;
  - SIGTERM → SIGKILL;
  - обробник сигналу зупиняє dashboard;
  - прапорці Streamlit; каталог стану XDG; ротація лога.
- **Вікно** (підставний `webview`):
  - заголовок «JULI», розміри;
  - стартова сторінка → URL; закриття → `stop()`;
  - сторінка помилки з екрануванням;
  - відсутня іконка не передається;
  - ідентичність Qt (і на справжньому PySide6: `desktopFileName() == "juli"`).
- **Один екземпляр:** lock і повідомлення другої копії.
- **Файли:** іконка — один SVG, шаблон посилається на неї; `install.sh` / `uninstall.sh` з підміненим `HOME` (справжній `~` не чіпається), `desktop-file-validate`.
- **`views.py`:**
  - без UI-тулкітів;
  - підписи, рядки гіпотез з `why:`, перевірки, докази, 6 observations, журнал;
  - події групи;
  - пошук гіпотез.

## 7. Шлях до нативного Qt (не зроблено, лише підготовлено)

1. `shell_qt.py` з `QWebEngineView` замість pywebview: `server.py` і UI не змінюються, PySide6 вже встановлено.
2. Нативні екрани Qt поверх `app/memory/map` (`reader`, `graph`, `dot` → `dot -Tsvg` → `QSvgWidget`) і `views.py`. Streamlit для них уже не потрібен.
