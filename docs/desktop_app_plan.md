# Десктопна програма JULI — план (pywebview)

*08.12.2026. План погоджено 08.12.2026 (рішення — розд. 11). Пункти, що зачіпають систему або залежності, позначено ⚠️.*

## 1. Мета

Нативне вікно **«JULI»** без браузера:
- запускає dashboard (Streamlit) у фоні;
- показує його всередині себе;
- має ярлик у меню Ubuntu з іконкою;
- **закриття вікна зупиняє dashboard**.

UI-оболонка відокремлена від читання пам'яті й генерації графа, щоб пізніше перейти на нативний Qt без переписування ядра.

## 2. Що є в системі (перевірено, нічого не встановлено)

| Що | Стан |
|---|---|
| Ubuntu 24.04.3, сесія **Wayland**, Python 3.12.3, `.venv` без system site-packages | — |
| `pywebview` | у PyPI 6.2.1; у venv немає |
| Бекенд GTK для pywebview | системні `python3-gi` 3.48 і `gir1.2-webkit2-4.1` (WebKitGTK 2.52) **є**, але venv їх не бачить. Extra `pywebview[gtk]` жорстко вимагає `PyGObject==3.50.0`, який у venv **збирається з джерел** і потребує dev-пакетів через apt |
| Бекенд Qt для pywebview | extra `pywebview[pyside6]` = `PySide6` + `QtPy`, **готові колеса з PyPI, без apt**. У PyPI: `PySide6` 6.12.1, `QtPy` 2.4.3 |
| Іконка, ярлики | `~/.local/share/applications/` існує; поточна іконка dashboard — емодзі 🌼 |

## 3. Бекенд pywebview — рішення ⚠️ Q1

| | **A. Qt (PySide6)** — рекомендую | B. GTK (WebKitGTK) |
|---|---|---|
| Встановлення | лише `pip` у venv: `pywebview[pyside6]` | `sudo apt install libgirepository1.0-dev libcairo2-dev` (+ компілятор) і збірка `PyGObject==3.50.0` у venv |
| Обсяг | великий: PySide6 з QtWebEngine — кілька сотень МБ у venv (точно виміряю й запишу в звіт) | малий: двигун уже є в системі |
| Рушій сторінки | Chromium (QtWebEngine) — той самий клас браузера, де ми перевіряли дошку | WebKit — Graphviz-WASM і Streamlit на ньому треба перевірити окремо |
| Перехід на нативний Qt пізніше | **без нових залежностей**: PySide6 уже буде; `QWebEngineView` → поступово нативні віджети | доведеться додати PySide6 пізніше |
| Wayland | Qt 6 підтримує нативно | підтримує |

**Рекомендую A.** Ти плануєш нативний Qt, і з A ми ставимо Qt один раз: системних пакетів і компіляції немає, а рушій той самий Chromium, на якому вже перевірено дошку. Ціна — розмір.

Версії фіксуються в окремому файлі `requirements-desktop.txt`, щоб не роздувати основні залежності: `pywebview==6.2.1`, `PySide6==6.12.1` (тягне `PySide6-Essentials` / `PySide6-Addons` тієї ж версії), `QtPy==2.4.3`, а також транзитивні `bottle`, `proxy_tools`, `typing_extensions` — точні версії, як їх розв'яже pip. Перед встановленням перевірю, що кожна версія вийшла щонайменше 2 тижні тому, і покажу список.

## 4. Архітектура: три шари

```
 ┌──────────── оболонка (замінна) ───────────┐
 │ app/desktop/shell_webview.py  (pywebview)  │  пізніше: shell_qt.py (QWebEngineView)
 └───────────────▲────────────────────────────┘     або повністю нативний Qt UI
                 │ лише URL + життєвий цикл
 ┌───────────────┴────────────────────────────┐
 │ app/desktop/server.py  DashboardServer      │  Streamlit як дочірній процес;
 │  (без GUI-імпортів)                         │  вільний порт, 127.0.0.1, health, stop
 └───────────────▲────────────────────────────┘
                 │ HTTP (локально)
 ┌───────────────┴────────────────────────────┐
 │ Streamlit UI: app/dashboard.py, app/pages/  │  лише відображення
 └───────────────▲────────────────────────────┘
                 │ функції Python
 ┌───────────────┴────────────────────────────┐
 │ ядро без UI: app/memory/map (reader, graph, │  використає і майбутній Qt UI
 │ dot, style) + новий views.py; monitoring,   │
 │ memory repository                           │
 └─────────────────────────────────────────────┘
```

1. **`app/desktop/server.py` — `DashboardServer`**, без імпортів GUI:
   - **старт:** обирає вільний порт на **127.0.0.1** (лише локально, назовні не відкрито) і запускає `.venv/bin/python -m streamlit run app/dashboard.py` з `--server.headless true`, `--server.address 127.0.0.1`, `--server.port N`, `--browser.gatherUsageStats false`, `--client.toolbarMode minimal` (без «Deploy»), `--server.runOnSave false`;
   - **окрема група процесів** (`start_new_session=True`): зупинка прибирає й усіх нащадків;
   - **готовність:** чекає на `GET /_stcore/health` = `ok` (таймаут 30 s, інакше помилка з останніми рядками лога);
   - **зупинка:** `SIGTERM` групі, 5 s очікування, потім `SIGKILL`. Ідемпотентна; викликається також з `atexit` і на `SIGINT` / `SIGTERM` самої програми — dashboard не лишається «сиротою»;
   - **лог:** `~/.local/state/juli/desktop.log` (XDG), з ротацією за розміром.
2. **`app/desktop/shell_webview.py`** — єдиний модуль, що імпортує `webview`:
   - вікно з заголовком **«JULI»**, 1400×900, мінімум 900×600;
   - спершу локальна сторінка «JULI запускається…», після health — `load_url`;
   - подія `closed` → `server.stop()`; помилка старту → сторінка з повідомленням і шляхом до лога.
3. **`app/desktop/__main__.py`** — `python -m app.desktop`: lock на один екземпляр (⚠️ Q3) → `DashboardServer` → оболонка.
4. **Відокремлення UI від ядра — що змінюю зараз.** Сторінка `app/pages/memory.py` поки сама будує рядки таблиць (гіпотези, деталі, зведення пошуку). Виношу це в **`app/memory/map/views.py`** — чисті функції без Streamlit: `hypothesis_rows`, `action_rows`, `evidence_rows`, `observation_rows`, `journal_rows`, `search_summary`, `incident_label`. Streamlit лише показує їх результат; майбутній Qt UI візьме ті самі функції, а граф — `to_dot` + `dot -Tsvg` → `QSvgWidget`. Поведінка сторінки не змінюється, і це закріплюють наявні тести AppTest.

Шлях до нативного Qt пізніше (не зараз):
- (1) `shell_qt.py` з `QWebEngineView` замість pywebview — `server.py` і UI не змінюються;
- (2) нативні Qt-екрани поверх `app/memory/map` (+ `views.py`) — Streamlit для них більше не потрібен.

## 5. Ярлик у меню Ubuntu та іконка

- **Іконка:** `assets/icons/juli.svg` — проста ромашка в стилі 🌼 (жовта серцевина, білі пелюстки, контур), без чужих логотипів, моя векторна. PNG 256×256 генерується з SVG через `rsvg-convert`, якщо він є, або через Chrome / `dot`-незалежний шлях. ⚠️ Q5.
- **Ярлик:** `deploy/desktop/juli.desktop.in` — шаблон з `@PROJECT@`:

```ini
[Desktop Entry]
Type=Application
Name=JULI
Comment=Local Linux diagnostic assistant
Exec=@PROJECT@/.venv/bin/python -m app.desktop
Path=@PROJECT@
Icon=juli
Terminal=false
Categories=System;Monitor;
StartupWMClass=juli
```

- **Встановлення без sudo** (⚠️ Q2) — `deploy/desktop/install.sh`:
  - копіює іконку в `~/.local/share/icons/hicolor/{scalable,256x256}/apps/`;
  - підставляє шлях проєкту в `~/.local/share/applications/juli.desktop`;
  - запускає `update-desktop-database ~/.local/share/applications` (якщо є).

  `uninstall.sh` прибирає ці файли.
- **Іконка в доці на Wayland.** GNOME зіставляє вікно з ярликом за `app_id`, а Qt бере його з `QGuiApplication.setDesktopFileName("juli")`. pywebview цього не виставляє, тому оболонка встановлює ім'я перед створенням вікна (через `QtPy`, лише якщо бекенд — Qt). Якщо цього не досить, док покаже загальну іконку — перевірю вручну і запишу в звіт.

## 6. Поведінка

| Подія | Що відбувається |
|---|---|
| запуск з меню | вікно «JULI» одразу показує «запускається…» (≈2–4 s), потім dashboard; сторінки dashboard / memory як у браузері |
| закрити вікно | Streamlit (уся група процесів) зупиняється; порт звільняється |
| Ctrl+C у терміналі / `kill` програми | те саме через обробник сигналу й `atexit` |
| друга спроба запуску | ⚠️ Q3: повідомлення «JULI вже відкрита», вихід |
| Streamlit не стартував за 30 s | сторінка помилки в вікні + шлях до лога; процес прибирається |
| таймер Collector | не залежить від програми, працює як раніше |

Що не змінюється: схема БД, пам'ять, правила, LLM / AgentCore, сторінки dashboard (крім виносу `views.py`), CLI.

## 7. Файли

| Файл | Зміна |
|---|---|
| `app/desktop/__init__.py`, `__main__.py`, `server.py`, `shell_webview.py` | нові |
| `app/memory/map/views.py` | новий: рядки таблиць і підписи без Streamlit |
| `app/pages/memory.py` | бере дані з `views.py` (поведінка та сама) |
| `assets/icons/juli.svg` (+ `juli-256.png`) | нові |
| `deploy/desktop/juli.desktop.in`, `install.sh`, `uninstall.sh` | нові |
| `requirements-desktop.txt` | нові закріплені залежності (Q1) |
| тести | `test_desktop_server.py`, `test_desktop_shell.py`, `test_memory_map_views.py`, `test_desktop_files.py` |
| `README.md`, `AGENTS.md`, `docs/desktop_app_report.md` | після реалізації |

## 8. Тести

- **`DashboardServer`** — на підставному «сервері» (крихітний Python-скрипт з `/_stcore/health` на вказаному порту), без Streamlit і без GUI:
  - вільний порт лише на 127.0.0.1;
  - очікування health;
  - таймаут дає зрозумілу помилку й прибраний процес;
  - `stop()` вбиває групу процесів, разом з онуком (перевірка, що PID зник);
  - `stop()` ідемпотентний;
  - `SIGTERM`-обробник і `atexit` викликають `stop`;
  - лог пишеться у вказаний каталог.
- **Оболонка** з підставним модулем `webview`:
  - `create_window(title="JULI", …)`;
  - спершу сторінка запуску, потім URL;
  - подія `closed` викликає `server.stop()`;
  - помилка старту — сторінка помилки;
  - `setDesktopFileName("juli")` для Qt.
- **`views.py`:** ті самі рядки, що показує сторінка (порівняння з AppTest на демо-інциденті).
- **Файли:** `.desktop` після підстановки валідний (`desktop-file-validate`, якщо є, інакше структурна перевірка); `install.sh` / `uninstall.sh` з `HOME`, підміненим на тимчасовий каталог (нічого в справжній `~`).
- **Ручна перевірка після встановлення:**
  - запуск з меню, видно dashboard і memory;
  - закрити вікно → `ss -ltn` без порту, `pgrep` без Streamlit;
  - друга спроба запуску;
  - іконка в меню й доці;
  - вимір розміру PySide6 у venv.

## 9. Встановлення (лише після «ок», і про кожен крок скажу заздалегідь)

1. ⚠️ `pip install -r requirements-desktop.txt` у `.venv` (Q1). Покажу точний список версій до запуску.
2. ⚠️ `deploy/desktop/install.sh`: файли тільки в `~/.local/share/...`, без sudo (Q2).

## 10. Питання

| # | Питання | Рекомендація |
|---|---|---|
| Q1 ⚠️ | Бекенд pywebview: Qt / PySide6 (лише pip, великий, той самий Qt для майбутнього переходу) чи GTK (системний WebKit, малий, але apt dev-пакети й збірка PyGObject)? | **Qt / PySide6** |
| Q2 ⚠️ | Ярлик та іконка — для користувача (`~/.local/share`, без sudo)? | **так** |
| Q3 | Лише один екземпляр програми одночасно? | **так**: друга спроба — повідомлення, вихід |
| Q4 | Яку сторінку відкривати при старті: dashboard (моніторинг + чат) чи одразу memory? | **dashboard**; memory — у навігації ліворуч |
| Q5 | Іконка: моя проста векторна ромашка (🌼-стиль) чи твій файл? | **моя**, заміниш, якщо буде своя |
| Q6 | Винести рядки таблиць Memory Map у `views.py` уже зараз (розд. 4.4)? | **так**: саме це робить UI відокремленим від ядра |

## 11. Рішення (08.12.2026)

- Q1: бекенд **Qt / PySide6** — той самий Qt, що й для майбутнього нативного варіанта. Точний список пакетів показати до встановлення; встановлювати в `.venv` лише після окремого «ок».
- Q2–Q6 — як рекомендовано.
