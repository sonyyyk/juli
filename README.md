# JULI

**A local, AI-assisted Linux diagnostic agent with an inspectable memory.**

JULI follows **Observe → Understand → Act**. Deterministic read-only tools
observe the system, a monitoring layer turns raw measurements into evidence, and
a local language model (via [Ollama](https://ollama.com)) explains that evidence
to a human. Every diagnosis — symptoms, hypotheses, checks, evidence and who
decided what — is kept in a journaled memory that you can browse, replay and
export as a figure.

JULI is a research prototype that accompanies the article *“Memory Mechanisms in
LLM-Based Agents: Retrieval, Reconstruction, and Long-Term Reasoning.”*

![Memory page: one incident as rings of observations, hypotheses, checks and evidence](docs/figures/memory_v2/case002_cpu.png)

## Principles

- **Local-first.** Data stays on the machine; the model runs locally.
- **No shell for the model.** The language model cannot run tools or change the
  system; tools are deterministic and read-only.
- **No invented data.** Missing data is reported as unknown, never guessed or
  assumed to be zero.
- **Evidence, not impressions.** An anomaly is not automatically an incident,
  similarity does not prove causality, and running an action does not prove it
  helped.
- **Accountable memory.** Every change is journaled with its actor: you
  (`user`), JULI's deterministic code (`rule`) or the model (`llm`). The model
  may only propose; it cannot confirm or refute anything.

## Screenshots

| Home: chat and memory graph | Home: an open incident |
|---|---|
| ![Home page: the chat panel on the left, the memory graph with hypothesis cards and the strip of values on the right](docs/figures/ui/home_page.png) | ![Home page with an open incident: its status and read-only chronology](docs/figures/ui/home_case_page.png) |

| Monitoring | Desktop start page |
|---|---|
| ![Monitoring page: the horizon and five isometric components with live values](docs/figures/ui/monitoring_page.png) | ![Last frame of the desktop start animation: the J mark with the honey dot](docs/figures/ui/start_page_j.png) |

Screenshots of 2026-12-13, taken from a copy of a local database.

## Status

The memory layer, the main research subject, is specified in
[`docs/MEMORY_DATA_MODEL_v1.md`](docs/MEMORY_DATA_MODEL_v1.md) and is at step
**M5a of M7**: incidents, observations, read checks, hypotheses, evidence links
and automatic hypothesis status rules work, and the incident chat works from the
terminal and on the Home page: the local model proposes hypotheses, checks and
evidence links, code validates them, and only the user accepts them (M5a, M5b;
schema version 4). Translations of English statements (M5c) are not ready.
JULI's general chat does not use memory.

| | What |
|---|---|
| **Done** | 9 read-only tools (CPU, memory, disk, system state, Linux PSI, processes, top processes, process info, network I/O) · snapshot Collector with a systemd user timer · monitoring analysis (thresholds, persistent series, PSI, data quality, freshness) · Context Builder and chat with a local model · memory M1–M4.1 (schema, journal, incident CLI, checks, hypotheses, rules, observations from monitoring) · M5a–M5b incident chat in the terminal and on Home: LLM proposals with validation, a consistency guard for evidence links, a proposal journal, proposal cards with accept / reject, and start / close / reopen buttons · dashboard with three pages: Home (chat, incidents, memory graph), Monitoring (isometric view), Memory (case rings: read-only, Replay, figure export) · desktop app with the J mark · brand palette and local fonts · `JULI_*` configuration · schema migrations with automatic backup · data privacy: private data folder, sanitizing of everything written to memory, snapshot and backup retention (off by default), optional database encryption (SQLCipher, `main.py db ...`) |
| **Partial** | Tool layer: 3 of 7 planned categories (System, Processes, Network); Services, Containers, Filesystem and Logs have no tools yet · Monitoring: no baseline detection, USE Method or Four Golden Signals; PSI is read live, not stored · Chat sees the monitoring context only; the model cannot call tools |
| **Not yet** | Memory steps M5c–M7: translated statements (M5c, next step), consolidation into knowledge, retrieval · automatic anomaly → incident transition · outcome evaluation and knowledge extraction · action tools and the Risk Analyzer (human approval of HIGH / CRITICAL actions) · diagnostic planner · the Settings page (the gear in the header is a placeholder) |

## How the memory works

An **incident** collects what was seen and what was checked:

- **Observations** describe the symptom (typed in, or imported from monitoring
  snapshots and anomalies). They are not evidence.
- **Hypotheses** are possible causes. Status: `proposed` → `testing` →
  `supported` ✓ / `refuted` ✗ / `inconclusive`.
- **Checks** run one read-only tool. Each one records the action, the sanitized
  tool result and, if the tool succeeded, **evidence** with a deterministic
  summary.
- **Links** say that a piece of evidence *supports* or *contradicts* a
  hypothesis, always with a reason (`why:`).
- **Rules** (actor `rule`) set the hypothesis status from the live links:

  | Links from tool evidence | Status |
  |---|---|
  | only supports | `supported` |
  | only contradicts | `refuted` |
  | both | stays `testing` (conflicting evidence) |

  Contradicting evidence that does not come from a tool blocks `supported` but
  does not refute. A final status moves again only after a new link or your
  `retest`. Links made by the model never drive the rules.

Every change goes to the journal (`memory_events`). The Memory Map replays it
step by step. Here is the same incident exported for the paper:

![Exported memory graph of the incident “CPU overloaded (run 2)”](docs/figures/JULI_case_run2_memory_en.png)

## Quick start

Requirements:

- Linux. PSI needs `/proc/pressure/*`; without it PSI is reported as unavailable.
- Python 3.10 or newer (developed with 3.12).
- Ollama with a model, only for the chat.
- Graphviz (`sudo apt install graphviz`), only to export graphs as SVG / PNG.

```bash
git clone git@github.com:sonyyyk/juli.git ~/projects/juli   # the systemd unit expects this path
cd ~/projects/juli
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # runtime + pytest (runtime only: requirements.txt)
.venv/bin/python main.py init-db                # create or migrate data/juli.db (safe to repeat)

ollama pull qwen3.5:4b                          # the default model, for the chat

.venv/bin/python main.py collect                # snapshots every 10 s (Ctrl+C to stop),
                                                # or install the systemd timer (below) instead
.venv/bin/python -m streamlit run app/dashboard.py   # the dashboard, from the repo root
```

For a window instead of a browser tab, see [Desktop app](#desktop-app).

Run Streamlit as `python -m streamlit` from the repository root: the plain
`streamlit` executable does not find the `app` package, and the theme in
`.streamlit/config.toml` is read from the current directory.

## Usage

### Dashboard

`app/dashboard.py` is a router: the JULI header (the J mark, **Головна ·
Моніторинг · Пам'ять** and a settings gear that is not active yet) is drawn on
every page. The interface text is in Ukrainian. The dashboard listens on 127.0.0.1 only
and sends no usage statistics (`.streamlit/config.toml`); to open it from the
network you must change that file deliberately.

- **Home (Головна).** On the left, a panel with a switch **«Розмова |
  Інциденти N»**:
  - *Розмова* is the ordinary JULI chat over the monitoring context. It never
    writes to memory.
  - *Інциденти* lists the open incidents, each with the button of its status in
    its row, and the closed ones in a folded list. **«+ Відкрити новий інцидент»** opens
    one (the same as `incident open`). An incident shows its status, its
    chronology and the buttons of its status: **«Почати розслідування»**,
    **«Закрити…»** (resolved / unresolved, a summary, optionally a supported
    hypothesis as the cause) , **«Відкрити знову…»** (with a reason) and
    **«Відкритий помилково…»** (with a reason): the incident is closed, marked
    and hidden from the lists, the counters and the statistics; nothing is
    deleted, the Memory page shows it with the filter «показати помилкові» and
    reopening clears the mark. While
    it is investigated, **«Запитайте JULI про цей інцидент»** is the incident chat
    (M5b): JULI's proposals appear as cards (Гіпотеза / Перевірка / Зв'язок, with
    ✓ / ? / ✗ from the consistency guard for links); **«Прийняти»** makes the
    record (a check runs its read tool only then), **«Відхилити»** asks why.

  On the right, the memory graph: hypothesis cards from memory around the J mark
  (✓ supported, ✗ refuted), and a strip of current CPU, memory, disk and network
  values. The page refreshes every 10 s, only while it is visible.
- **Monitoring (Моніторинг).** A dark horizon and five live isometric
  components (CPU, memory, disk, network, JULI's memory), the current state in
  one sentence, and the recent values and PSI below. It refreshes every 10 s;
  nothing is drawn for a value that is not known. On half a screen the five
  objects stand in one column. `JULI_REDUCE_MOTION=1` turns
  the motion off.
- **Memory (Пам'ять).** The Memory Map, see [below](#memory-map).

### Monitoring and chat in the terminal

```bash
.venv/bin/python main.py collect [--interval 5 | --once]   # snapshot Collector
.venv/bin/python main.py analyze                           # one monitoring cycle, short summary
.venv/bin/python main.py analyze --context                 # the exact context sent to the model
.venv/bin/python main.py chat                              # terminal chat: /context, /clear, /exit
```

Monitoring data is **fresh** only if the newest snapshot is younger than 3 × the
Collector interval (30 s by default). Otherwise `analyze` reports `stale` or
`no_data`, and the model is told that the current state is unknown.

JULI always sends `think` to Ollama and defaults to `think=false`. Thinking
models such as Qwen 3.5 otherwise reason by default, which made answers several
times slower in local tests. Set `JULI_OLLAMA_THINK=true` to turn reasoning on.

### Background collection (systemd user timer)

The timer runs `collect --once` every 10 s while you are logged in. Linger is
not enabled, so nothing is collected after logout or during suspend; the
analysis reports such gaps. The unit runs JULI from `~/projects/juli`; edit
`WorkingDirectory` and `ExecStart` if your clone is elsewhere.

```bash
cp deploy/systemd/juli-collector.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now juli-collector.timer    # stop: disable --now
journalctl --user -u juli-collector.service -f        # logs
```

Do not run `main.py collect` by hand while the timer is active: snapshots would
be written twice. Details: [`docs/collector_service_report.md`](docs/collector_service_report.md).

### Investigating an incident

A whole investigation from the terminal. Ids accept unique prefixes of 8+
characters (`48cfb117` for `inc_48cfb117…`).

```bash
# 1. Open the incident and start investigating
.venv/bin/python main.py incident open "CPU overloaded" --symptom "The fan is loud, CPU at 100%"
.venv/bin/python main.py incident start <inc>

# 2. Add the symptom from monitoring (observations, not evidence)
.venv/bin/python main.py incident observe <inc> --snapshot latest
.venv/bin/python main.py incident observe <inc> --anomalies --dry-run   # preview, then without --dry-run

# 3. Write down possible causes
.venv/bin/python main.py incident hypothesis add <inc> "CPU load is caused by Ollama model inference"
.venv/bin/python main.py incident hypothesis add <inc> "CPU load is caused by multiple yes processes"

# 4. Check with a read-only tool (with --hypothesis: proposed -> testing)
.venv/bin/python main.py incident check <inc> list_top_processes --param limit=5 --param sort_by=cpu --hypothesis <hyp>

# 5. Link the evidence; the rules set the statuses
.venv/bin/python main.py incident link <ev> supports <hyp1> --reason "All top-5 CPU processes are 'yes'"
.venv/bin/python main.py incident link <ev> contradicts <hyp2> --reason "Ollama is not among the top-5"

# 5a. Or ask JULI: it proposes, you decide (M5a)
.venv/bin/python main.py incident chat <inc> "Яку перевірку зробити, щоб розрізнити гіпотези?"
.venv/bin/python main.py incident accept <prop>                  # or: reject <prop> --reason "..."

# 6. Look at it and close it
.venv/bin/python main.py incident show <inc>
.venv/bin/python main.py incident close <inc> --resolved --summary "Stopped the yes processes"
```

More commands:

| Command | What it does |
|---|---|
| `incident list [--status …]` | incidents, optionally by status |
| `incident close <inc> --unresolved --summary …` | close without a found cause |
| `incident mistake <inc> --reason …` | close an incident opened by mistake and hide it (`incident list --all` shows it) |
| `incident reopen <inc> --reason …` | back to `investigating` |
| `incident check <inc> <tool> --param k=v [--no-payload]` | any read tool; `--no-payload` does not print the stored output |
| `incident hypothesis list <inc>` | hypotheses with statuses |
| `incident hypothesis conclude <hyp> inconclusive --reason …` | give up on a hypothesis for now |
| `incident hypothesis retest <hyp> --reason …` | reopen a final hypothesis for testing |
| `incident link refute <rel> --reason …` | withdraw a wrong link (the rules re-evaluate) |
| `incident hypothesis add <inc> "…" --claim top_process:cpu:NAME` | a hypothesis with a structured claim (`top_process:cpu\|memory:NAME`, `resource_above:cpu\|memory\|disk:N`) that the consistency guard can check |
| `incident link … --override --reason …` | make a link the guard refuses because it contradicts the stored evidence; recorded as `OVERRIDE` |
| `incident chat <inc> "…"` | one turn of the incident chat (only while investigating): JULI's answer and up to 3 proposals; nothing is applied |
| `incident proposals <inc> [--all] [--stats]` | pending (or all) proposals; `--stats`: turns, parse results, valid / accepted shares, median latency; `incident proposals --stats` counts all incidents, those opened by mistake are left out and counted separately |
| `incident accept <prop> [--reason …]` | accept a proposal: the record is made now; a proposed check runs its read tool only now |
| `incident reject <prop> --reason …` | reject a proposal |

Statuses: `open → investigating → resolved | unresolved`, and `reopen` back to
`investigating`. `open` stores the host context (OS, kernel, architecture,
Python, JULI and schema versions; the host name is stored as `<host>`).

Everything written to memory is sanitized (see [Data and privacy](#data-and-privacy)),
and stored tool output is limited to 64 KiB.

A tool `error` fails the check (exit code 1) and is not evidence.

**Incident chat (M5a).** The model sees the incident with short aliases (H1, E1,
…), answers in Ukrainian and may propose hypotheses (in English, with an optional
claim), read checks and evidence links as JSON (Ollama structured output). Code
validates every proposal; every proposal, even an invalid one, stays in the
`llm_proposals` journal. The **consistency guard** compares a supports /
contradicts link with the stored tool result when the hypothesis has a claim: a
link that contradicts it cannot be accepted, and a manual `incident link` needs
`--override` (Case study 002, "Chrome"). Closing an incident expires its pending
proposals. Settings: `JULI_INCIDENT_CONTEXT_MAX_CHARS` (6000),
`JULI_INCIDENT_NUM_PREDICT` (1024).

### Memory Map

The **Пам'ять** page shows one incident as **rings around the symptom**
(observations, hypotheses, checks, evidence) in the HUD style of the brand. It is
read-only: it opens the database with `mode=ro` and never writes, migrates or
creates it.

- **Left:** the incident list with search (title, symptom, hypotheses, evidence)
  and filters (status, has refuted, conflicting evidence, tool; the period is in
  the bottom bar), and **what to check next**: open cases with hypotheses in
  `testing` or JULI's pending proposals, with a button to the case on Home.
- **Centre:** the case's rings. Hypotheses carry ✓ ? ✗ and a "rule" tag when a
  rule set the status; a chain winds clockwise (hypothesis → check → evidence);
  `supports` / `contradicts` links are arcs. The cause chain
  (incident → cause → its checks → the evidence that supports it) glows gold.
  Click or Tab + Enter on a card to choose it. The second mode is the
  **hypothesis search** across incidents; "whole memory" comes with M6.
- **Right:** the chosen node (status, who set it and why, claim, links with
  reasons, full data), **Replay** (a slider and ◀ ▶ over the journal; positions
  never move, later records are hidden, statuses are those of the step) and the
  **memory journal** (the last events, and every table on request).
- **Bottom:** memory totals, graph filters (node type, link class), the graph
  language (UK / EN) and **export for the article**: `.dot` (as Figure 2), and
  the rings as `.svg`, dark or "paper" (white, for print).

Records are shown by short names (`H1`, `A1`, `E1`, `O1`); the full ids are only
under "full node data" (*Повні дані вузла*).

Export a graph as a figure (also read-only):

```bash
.venv/bin/python main.py memory graph <inc> --out memory.png              # .svg / .png need Graphviz
.venv/bin/python main.py memory graph <inc> --out memory.svg --lang en --step 12   # as after 12 events
```

`.dot` works without Graphviz. The page itself needs nothing extra: the rings
are an SVG drawn by the page (`app/memory/map/rings.py`, `rings_scene.py`).

### Desktop app

The **JULI** window (pywebview with Qt / PySide6) starts the dashboard in the
background on `127.0.0.1` and shows it inside. Closing the window stops the
dashboard. Only one copy runs at a time. The window, too, runs the dashboard on
127.0.0.1 only and without usage statistics.

```bash
.venv/bin/pip install -r requirements-desktop.txt   # once (~680 MB)
deploy/desktop/install.sh                           # menu entry for this user, no sudo
.venv/bin/python -m app.desktop                     # or Activities → JULI
deploy/desktop/uninstall.sh                         # remove the menu entry
```

To try a branch before merging it, run `deploy/demo/window.sh` in its checkout:
the window opens on a separate demo database in `~/juli-demo/<branch>/`; the real
database is not used.

The icon is the J mark. The source files are in `docs/design/brand/`;
`assets/icons/` holds the copies the app uses:

- `juli.svg` — the mark: the window, the menu entry and the header logo;
- `juli-small.svg` — the small mark for 16–32 px and the favicon;
- `juli-alert.svg` — the header logo while an anomaly is active;
- `juli-start-anim.html` — the start page: the honey dot rolls along the mark
  once, then the page fades into the dashboard;
- `png/` — PNG sizes made by `deploy/desktop/render_icons.py`.

Logs: `~/.local/state/juli/desktop.log`.

### Brand and colours

All colours come from one place, [`app/palette.py`](app/palette.py): the ten
brand colours of 2026-12-09, with the honey gold `#F0C844` (the one accent) and
`#D9AC2A`. Every text pair is checked for WCAG contrast (≥ 4.5:1) by the tests,
and the Streamlit theme `.streamlit/config.toml` mirrors the palette.
Hypothesis statuses look the same everywhere, always with their mark: supported
✓ `#3B5443`, testing ? `#F0C844`, refuted ✗ `#2E2622` (the brand has no red).

Fonts are local files in `app/static/fonts/` (OFL): Unbounded for headings, IBM
Plex Sans for text; the base text size is 17 px. Details:
[`docs/brand_report.md`](docs/brand_report.md),
[`docs/design_honey_report.md`](docs/design_honey_report.md).

## Configuration

All settings are environment variables, read when used. An invalid value raises
an error that names the variable.

| Variable | Default | Meaning |
|---|---|---|
| `JULI_DB_PATH` | `<repo>/data/juli.db` | SQLite database; a relative path is resolved against the current directory |
| `JULI_DB_ENCRYPTION` | `off` | `on`: the database is encrypted with SQLCipher, the key comes from the system keyring (see Data and privacy) |
| `JULI_COLLECTOR_INTERVAL_SECONDS` | `10` | Collector interval; also sets the freshness limit (3 ×) |
| `JULI_RECENT_WINDOW_MINUTES` | `15` | Length of the "recent" monitoring window |
| `JULI_MONITORING_CONTEXT_MAX_CHARS` | `4000` | Size limit of the monitoring context for the model |
| `JULI_REDUCE_MOTION` | `false` | Show the dashboard without motion: `1/0`, `true/false`, `yes/no`, `on/off` |
| `JULI_SNAPSHOT_RETENTION_DAYS` | `0` | `main.py maintenance` deletes snapshots older than this; `0` keeps all |
| `JULI_BACKUP_KEEP` | `0` | Database backups to keep (also after a migration); `0` keeps all |
| `JULI_OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama URL |
| `JULI_OLLAMA_MODEL` | `qwen3.5:4b` | Ollama model |
| `JULI_OLLAMA_TIMEOUT_SECONDS` | `120` | Request timeout |
| `JULI_OLLAMA_THINK` | `false` | Model reasoning: `true/false`, `1/0`, `yes/no` |
| `JULI_OLLAMA_NUM_CTX` | `16384` | Context window in tokens (≥ 2048) |
| `JULI_OLLAMA_TEMPERATURE` | `0.2` | Sampling temperature, 0 to 2 |
| `JULI_OLLAMA_SEED` | not set | Seed for reproducible runs |

For example, a separate test database:

```bash
JULI_DB_PATH=/tmp/juli-test.db .venv/bin/python main.py collect --interval 5
```

## Tests

```bash
.venv/bin/python -m pytest -q
```

Run from the repository root. Tests use temporary databases and never modify
`data/juli.db`. State on 2026-12-13: 1307 tests pass (plus 47 subtests); the SQLCipher tests are skipped without `sqlcipher3`.

## Project layout

```text
main.py                  CLI entry point
app/config.py            JULI_* configuration
app/core/                database schema, migrations, Collector; files.py (file permissions),
                         retention.py (snapshot and backup retention); db_driver.py (the one
                         way to open the database, plain or SQLCipher), keystore.py (key in
                         the keyring), encryption.py + db_cli.py (main.py db ...)
app/tools/               read-only tools and the tool registry
app/models/              Observation model
app/monitoring/          history reader, anomalies, temporal analysis, PSI, significance, analysis
app/agent/, app/llm/     Agent Core, Context Builder, Ollama provider
app/memory/              memory model: models, transitions, repository, rules, incident CLI, sanitizing;
                         home_view.py shapes incidents and cards for the Home page
app/memory/map/          Memory Map: read-only reader, graph, DOT, rings layout and SVG, UI-free views
app/dashboard.py         Streamlit router of the pages
app/views/               the pages: home.py, monitoring.py, memory.py (Memory Map)
app/ui/                  page parts: frame (header), live (shared monitoring reading),
                         home_graph (memory graph component), iso (isometric monitoring), vitals, headline
app/palette.py           the colour palette; app/streamlit_style.py applies it to Streamlit
app/static/fonts/        Unbounded and IBM Plex Sans (OFL)
app/desktop/             desktop app: dashboard server (no GUI) and the pywebview window
assets/icons/            the J mark, its small and alert versions, the start animation, PNG sizes
deploy/                  systemd user timer and the desktop menu entry
dataset_collection/      standalone dataset collection, sanitization and validation scripts
tests/                   pytest suite
docs/                    specification, plans and reports (mostly in Ukrainian), figures
```

## Documentation

- [`docs/MEMORY_DATA_MODEL_v1.md`](docs/MEMORY_DATA_MODEL_v1.md) — the memory
  specification (section 9 overrides sections 1–4).
- `docs/memory_m*_plan.md` / `docs/memory_m*_report.md` — the memory steps,
  one plan and one report each; the latest is
  [`docs/memory_m4_1_report.md`](docs/memory_m4_1_report.md).
- [`docs/STATUS_2026-12-08.md`](docs/STATUS_2026-12-08.md) — a full state
  report of 2026-12-08.
- [`docs/home_v3_report.md`](docs/home_v3_report.md) — the Home page and the
  header; [`docs/monitoring_iso_plan.md`](docs/monitoring_iso_plan.md) — the
  isometric Monitoring page.
- [`docs/improvements_visual_2026-12-15.md`](docs/improvements_visual_2026-12-15.md) —
  the changes after the visual test (five packages);
  [`docs/improvements_1_report.md`](docs/improvements_1_report.md) — packages 1 + 2.
- [`docs/brand_report.md`](docs/brand_report.md),
  [`docs/design_honey_report.md`](docs/design_honey_report.md) — the brand,
  the J mark and the honey palette.
- [`docs/memory_map_report.md`](docs/memory_map_report.md),
  [`docs/desktop_app_report.md`](docs/desktop_app_report.md),
  [`docs/collector_service_report.md`](docs/collector_service_report.md).
- [`docs/STAGE_0_STABILIZATION.md`](docs/STAGE_0_STABILIZATION.md) — the
  stabilization stage (closed).
- [`docs/BACKLOG.md`](docs/BACKLOG.md) — what is planned next.

History (superseded, kept for reference):
[`docs/ui_palette_report.md`](docs/ui_palette_report.md) (the earlier palette),
[`docs/JULI_UI_spec_v2_living_bloom.md`](docs/JULI_UI_spec_v2_living_bloom.md)
(the earlier UI with the flower).

## Paper snapshot

The article describes the code at commit
[`875b225`](https://github.com/sonyyyk/juli/commit/875b225) (2026-11-07). The
code has changed since then; this README describes the current `main`.

## Data and privacy

**What and where.** Everything stays on this computer, in one SQLite database
(`data/juli.db`, or `JULI_DB_PATH`): monitoring snapshots (CPU, memory and disk
usage with a time) and JULI's memory (incidents, observations, hypotheses,
checks, tool results, evidence, links and the journal). Migrating an existing
database first makes a backup beside it: `<db>.backup-YYYYMMDD-v<old version>`.
`data/*.db` and the backups are not tracked by git. Nothing is sent anywhere:
the model runs in the local Ollama.

**Who can read it.** Only you: a database folder and files that JULI creates
get the modes 0700 and 0600, and JULI never changes the modes of existing ones
(for an older `data/` folder run `chmod 700 data && chmod 600 data/juli.db*`).
The dashboard listens on 127.0.0.1 only and sends no usage statistics.

**What is not collected or is sanitized.**

- Tools never read command lines, environment variables, executable paths,
  process owners, working folders, open files or connections (tested for every
  tool).
- Every text and JSON field written to memory, tool output included, is
  sanitized: your home directory → `~`, any other `/home/<name>` →
  `/home/<user>`, your user name → `<user>`. The host name is stored as
  `<host>`. Records written before this rule are not rewritten.

**How long.** By default JULI keeps everything. `main.py maintenance` deletes
monitoring snapshots older than `JULI_SNAPSHOT_RETENTION_DAYS` (except those
memory refers to) and backups beyond the newest `JULI_BACKUP_KEEP`; it never
deletes memory records. Both values are `0` (off) unless you set them; preview
with `--dry-run`, which opens the database read-only:

```bash
JULI_SNAPSHOT_RETENTION_DAYS=30 JULI_BACKUP_KEEP=3 .venv/bin/python main.py maintenance --dry-run
```

`deploy/systemd/juli-maintenance.{service,timer}` can run it daily. They are
not installed by default and keep everything as shipped (values `0`): turn the
timer and values above `0` on only deliberately.

**Encryption.** The disk of this laptop is not encrypted, so the database can be
encrypted with SQLCipher (`sqlcipher3-binary`, in `requirements.txt`). It protects
the file against a stolen laptop or a copied file, not against a program already
running in your session.

- *Turn on:* `main.py db encrypt` (stop the Collector first; `--dry-run` only
  checks). It makes a verified backup, writes an encrypted copy, checks it by
  content (schema version, `integrity_check`, rows of every table), stores the key
  and then swaps the files. Then set `JULI_DB_ENCRYPTION=on` for every JULI process,
  e.g. in `~/.config/environment.d/juli.conf`, then `systemctl --user daemon-reload`
  (the Collector picks it up) and log out and in again (the desktop window and
  terminals started earlier do not see it). With `on`, JULI refuses a plaintext
  database and never creates one without the key; with `off`, it refuses an
  encrypted one.
- *The key* is a random 256-bit key, stored in the GNOME keyring (Secret Service,
  through `secret-tool`: `sudo apt install libsecret-tools`) under
  `application=juli-database` and the database's absolute path. The login keyring
  is locked with your login password, so the protection is as strong as that
  password. JULI never writes the key to a file, a log or the environment, and it
  asks the keyring on every connection. If the keyring is locked or missing, JULI
  stops with an error and the Collector skips its run (one line in the journal,
  exit code 1, no traceback).
- *Recovery key:* `db encrypt` shows it once. Write it down on paper or in a
  password manager, not in a file on this laptop.
- *Lost keyring* (new account, reinstall, moved database): `main.py db
  restore-key` asks for the recovery key without echo, checks that it opens the
  database and stores it. **Without the key the data cannot be recovered.**
- *Exposed recovery key:* `main.py db rekey` (stop the Collector first;
  `--dry-run` only checks) makes a verified copy under the old key, changes the key
  in place (`PRAGMA rekey`), checks the data under the new key and that the old key
  no longer opens the file, stores the new key and shows the new recovery key once.
  If the keyring does not take the new key, the database goes back to the old one.
  Copies still encrypted with the old key are listed and left unchanged.
- *Turn off:* `main.py db decrypt`, then `JULI_DB_ENCRYPTION=off`. The key stays
  in the keyring.
- *Copies:* a migration backup of an encrypted database is encrypted with the same
  key. `main.py db status` shows the state (never the key) and how many
  unencrypted database files are in the data folder.

**Old plaintext copies stay until you decide.** JULI deletes nothing here. After
encryption the original is kept as `juli.db.plaintext-YYYYMMDD` (mode 600), next to
the older plaintext `juli.db.backup-*` files, and every `db rekey` leaves a verified
copy under the previous key. While a plaintext file exists, encryption does not
protect against theft; a copy under an old key is as safe as that old key. `main.py db encrypt-backups` writes a verified
encrypted `<copy>.enc` beside each of them and prints a command to remove the
plaintext ones; whether and when to run it is your decision. On an unencrypted
SSD, removed files may remain recoverable for a while; no command can guarantee
the old blocks are gone. `.enc` copies of backups count as backups for
`JULI_BACKUP_KEEP`.

## License

License: not yet chosen.
