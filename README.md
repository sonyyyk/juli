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

![Memory Map: one incident as a graph of observations, hypotheses, checks and evidence](docs/figures/ui/memory_page.png)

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

| Dashboard | Desktop start page |
|---|---|
| ![Dashboard with CPU, RAM and disk usage and the chat panel](docs/figures/ui/dashboard_page.png) | ![Start page of the desktop app with the JULI flower](docs/figures/ui/start_page.png) |

## Status

The memory layer, the main research subject, is specified in
[`docs/MEMORY_DATA_MODEL_v1.md`](docs/MEMORY_DATA_MODEL_v1.md) and is at step
**M4.1 of M7**: incidents, observations, read checks, hypotheses, evidence links
and automatic hypothesis status rules work. JULI's chat does not use or write
memory yet.

| | What |
|---|---|
| **Done** | 8 read-only tools (CPU, memory, disk, system state, Linux PSI, processes, top processes, process info) · snapshot Collector with a systemd user timer · monitoring analysis (thresholds, persistent series, PSI, data quality, freshness) · Context Builder and chat with a local model · memory M1–M4.1 (schema, journal, incident CLI, checks, hypotheses, rules, observations from monitoring) · Memory Map (read-only board, Replay, figure export) · desktop app · `JULI_*` configuration · schema migrations with automatic backup |
| **Partial** | Tool layer: 2 of 7 planned categories (System, Processes); Services, Network, Containers, Filesystem and Logs have no tools yet · Monitoring: no baseline detection, USE Method or Four Golden Signals; PSI is read live, not stored · Chat sees the monitoring context only; the model cannot call tools |
| **Not yet** | Automatic anomaly → incident transition · memory steps M5–M7: Incident Chat, consolidation into knowledge, retrieval · outcome evaluation and knowledge extraction · action tools and the Risk Analyzer (human approval of HIGH / CRITICAL actions) · diagnostic planner |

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
git clone git@github.com:sonyyyk/juli.git
cd juli
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # runtime + pytest (runtime only: requirements.txt)
.venv/bin/python main.py init-db                # create or migrate data/juli.db (safe to repeat)

ollama pull qwen3.5:4b                          # the default model, for the chat

.venv/bin/python main.py collect                # snapshots every 10 s (Ctrl+C to stop) ...
.venv/bin/python -m streamlit run app/dashboard.py   # ... and the dashboard, from the repo root
```

Run Streamlit as `python -m streamlit` from the repository root: the plain
`streamlit` executable does not find the `app` package, and the theme in
`.streamlit/config.toml` is read from the current directory.

## Usage

### Monitoring and chat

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
analysis reports such gaps.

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

# 6. Look at it and close it
.venv/bin/python main.py incident show <inc>
.venv/bin/python main.py incident close <inc> --resolved --summary "Stopped the yes processes"
```

More commands:

| Command | What it does |
|---|---|
| `incident list [--status …]` | incidents, optionally by status |
| `incident close <inc> --unresolved --summary …` | close without a found cause |
| `incident reopen <inc> --reason …` | back to `investigating` |
| `incident check <inc> <tool> --param k=v [--no-payload]` | any read tool; `--no-payload` does not print the stored output |
| `incident hypothesis list <inc>` | hypotheses with statuses |
| `incident hypothesis conclude <hyp> inconclusive --reason …` | give up on a hypothesis for now |
| `incident hypothesis retest <hyp> --reason …` | reopen a final hypothesis for testing |
| `incident link refute <rel> --reason …` | withdraw a wrong link (the rules re-evaluate) |

Statuses: `open → investigating → resolved | unresolved`, and `reopen` back to
`investigating`. `open` stores the host context (hostname, OS, kernel,
architecture, Python, JULI and schema versions).

Stored tool output is sanitized and limited to 64 KiB:

- your home directory → `~`;
- any other `/home/<name>` → `/home/<user>`;
- your user name → `<user>`.

A tool `error` fails the check (exit code 1) and is not evidence.

### Memory Map

The **memory** page of the dashboard is a read-only board of JULI's memory. It
opens the database with `mode=ro` and never writes, migrates or creates it.

- **Incident list** with search (title, symptom, hypotheses, evidence) and
  filters (status, period, has refuted, has conflicting evidence, tool). Each
  row has ✓ / ✗ / ? counters.
- **Graph:** the incident, observations (grouped), hypotheses coloured by status
  (always with ✓ ? ✗), checks, results, evidence, and `supports` / `contradicts`
  links with their reasons. It also shows who made each step: you, JULI's code
  or the model (in italics). The layout is vertical (larger) or horizontal (as
  in the paper).
- **Replay:** a slider over the journal; the graph shows each moment with the
  statuses of that moment.
- **Details** (every record and the journal) and **hypothesis search** across
  incidents.

Export a graph as a figure (also read-only):

```bash
.venv/bin/python main.py memory graph <inc> --out memory.png              # .svg / .png need Graphviz
.venv/bin/python main.py memory graph <inc> --out memory.svg --lang en --step 12   # as after 12 events
```

`.dot` works without Graphviz. The page itself needs nothing extra: Streamlit
draws the graph with its built-in Graphviz (WebAssembly, local).

### Desktop app

The **JULI** window (pywebview with Qt / PySide6) starts the dashboard in the
background on `127.0.0.1` and shows it inside. Closing the window stops the
dashboard. Only one copy runs at a time.

```bash
.venv/bin/pip install -r requirements-desktop.txt   # once (~680 MB)
deploy/desktop/install.sh                           # menu entry for this user, no sudo
.venv/bin/python -m app.desktop                     # or Activities → JULI
deploy/desktop/uninstall.sh                         # remove the menu entry
```

The icon is one file, `assets/icons/juli.svg`, used by the window, the menu
entry, the favicon and the dashboard logo. The start page plays
`assets/icons/juli-anim.svg` once (about 2 s). Logs:
`~/.local/state/juli/desktop.log`.

### Colours

All colours come from one place, [`app/palette.py`](app/palette.py): eight
colours, every text pair checked for WCAG contrast (≥ 4.5:1) by the tests. The
Streamlit theme `.streamlit/config.toml` mirrors it. Hypothesis statuses look
the same everywhere, always with their mark: supported ✓ `#3B5443`, testing ?
`#CACF85`, refuted ✗ `#280003`. Details:
[`docs/ui_palette_report.md`](docs/ui_palette_report.md).

## Configuration

All settings are environment variables, read when used. An invalid value raises
an error that names the variable.

| Variable | Default | Meaning |
|---|---|---|
| `JULI_DB_PATH` | `<repo>/data/juli.db` | SQLite database; a relative path is resolved against the current directory |
| `JULI_COLLECTOR_INTERVAL_SECONDS` | `10` | Collector interval; also sets the freshness limit (3 ×) |
| `JULI_RECENT_WINDOW_MINUTES` | `15` | Length of the "recent" monitoring window |
| `JULI_MONITORING_CONTEXT_MAX_CHARS` | `4000` | Size limit of the monitoring context for the model |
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
`data/juli.db`.

## Project layout

```text
main.py                  CLI entry point
app/config.py            JULI_* configuration
app/core/                database schema, migrations, Collector
app/tools/               read-only tools and the tool registry
app/models/              Observation model
app/monitoring/          history reader, anomalies, temporal analysis, PSI, significance, analysis
app/agent/, app/llm/     Agent Core, Context Builder, Ollama provider
app/memory/              memory model: models, transitions, repository, rules, incident CLI, sanitizing
app/memory/map/          Memory Map: read-only reader, graph, DOT, styles, UI-free views
app/dashboard.py         Streamlit dashboard; app/views/memory.py is the Memory Map page
app/palette.py           the colour palette; app/streamlit_style.py applies it to Streamlit
app/desktop/             desktop app: dashboard server (no GUI) and the pywebview window
assets/icons/            the icon and its start-page animation
deploy/                  systemd user timer and the desktop menu entry
dataset_collection/      standalone dataset collection, sanitization and validation scripts
tests/                   pytest suite
docs/                    specification, plans and reports (mostly in Ukrainian), figures
```

## Documentation

- [`docs/MEMORY_DATA_MODEL_v1.md`](docs/MEMORY_DATA_MODEL_v1.md) — the memory
  specification (section 9 overrides sections 1–4).
- `docs/memory_m*_plan.md` / `docs/memory_m*_report.md` — the memory steps,
  one plan and one report each.
- [`docs/memory_map_report.md`](docs/memory_map_report.md),
  [`docs/desktop_app_report.md`](docs/desktop_app_report.md),
  [`docs/collector_service_report.md`](docs/collector_service_report.md),
  [`docs/ui_palette_report.md`](docs/ui_palette_report.md).
- [`docs/STAGE_0_STABILIZATION.md`](docs/STAGE_0_STABILIZATION.md) — the
  stabilization stage (closed).
- [`docs/BACKLOG.md`](docs/BACKLOG.md) — what is planned next.

## Data

`data/*.db` and database backups are not tracked by git. Migrating an existing
database first makes a backup: `<db>.backup-YYYYMMDD-v<old version>`.
