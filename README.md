# JULI

JULI is a local, AI-assisted Linux system administration and diagnostic agent.
It follows **Observe → Understand → Act**: deterministic read-only tools observe
the system, a monitoring layer turns raw measurements into evidence, and a local
language model (via Ollama) explains that evidence to a human.

Design principles:

- local-first: data stays on the machine, the model runs locally;
- the language model has **no shell access** and cannot call tools or change the system;
- tools are deterministic and read-only;
- missing data is reported as unknown, never fabricated or assumed to be zero;
- an anomaly is not automatically an incident, and similarity does not prove causality.

JULI is a research prototype that accompanies the article *“Memory Mechanisms in
LLM-Based Agents: Retrieval, Reconstruction, and Long-Term Reasoning.”*

## Status

Stage 0 (technical stabilization, see `docs/STAGE_0_STABILIZATION.md`) is
closed. The memory layer, the main research subject, is specified in
`docs/MEMORY_DATA_MODEL_v1.md` and is at step **M4 of M7**: storage, incident
commands, recorded read checks, hypotheses with evidence links and automatic
hypothesis status rules exist; chat does not write to memory yet.

### Implemented

- **Read-only tools** (8, all `operation: read`) in a registry: `get_cpu_usage`,
  `get_memory_usage`, `get_disk_usage`, `get_system_state`, `get_system_pressure`
  (Linux PSI), `list_processes`, `list_top_processes` (top N by CPU measured over
  1 s, or by memory), `get_process_info` (CPU measured over 1 s). All return one
  result shape (`success` / `partial` / `error`, `data=None` on error). Process
  CPU is the percent of one core (100 = one full core).
- **Collector**: stores CPU / RAM / disk snapshots in SQLite; a failed cycle is
  logged and skipped, no values are invented.
- **Configuration** through `JULI_*` environment variables, and **schema
  versioning** with `PRAGMA user_version` (migration 1 = `system_snapshots`).
- **Monitoring analysis**: threshold anomalies, persistent series (temporal
  analysis), data-quality issues, PSI observations, deterministic significance
  evidence profiles (no severity is assigned), and a data freshness check with
  current / recent / historical sections.
- **Context Builder**: a compact text summary of monitoring results for the
  model (default limit 4000 characters, PSI included once).
- **Agent Core + Ollama provider**: conversation with a local model that
  receives the monitoring context; token usage is reported.
- **CLI** (`main.py`): `init-db`, `collect`, `analyze`, `analyze --context`, `chat`, `incident …`, `memory graph`.
- **Streamlit dashboard** with snapshot charts and a chat panel.
- **Dataset utilities** (`dataset_collection/`): read-only process data
  collection, sanitization and validation scripts.
- **Tests**: pytest suite (see [Tests](#tests)).

### Partially implemented

- **Tool layer**: only 2 of the 7 planned categories (System, Processes) have
  tools. Services, Network, Containers, Filesystem and Logs have none
  (`app/tools/services/` is an empty package).
- **Monitoring**: threshold-based and temporal analysis plus PSI. Baseline
  detection, the USE Method and the Four Golden Signals are not implemented.
  PSI is read live during analysis and is not stored with snapshots.
- **Agent Core**: answers questions using the monitoring context only. The model
  cannot run tools, and there is no diagnostic planner.
- **Collector operation**: started manually from the terminal; there is no
  systemd service.
- **Memory (step M1)**: schema version 2 with the nine memory tables, dataclass
  models and a repository (`app/memory/`) that rejects forbidden status changes
  (the LLM may only propose) and journals every change in `memory_events`.
  Migrating an existing database first makes a backup
  (`<db>.backup-YYYYMMDD-v<old version>`).
- **Incidents (step M2)**: `main.py incident open / start / list / show / close /
  reopen`. A person opens and closes incidents; every status change is journaled
  with `actor = user`.
- **Read checks (step M3)**: `main.py incident check <id> <tool>` runs one read
  tool and records diagnostic action -> sanitized tool result -> evidence.
- **Hypotheses and rules (step M4)**: `incident hypothesis add / list / conclude /
  retest` and `incident link`; deterministic rules (actor `rule`) set
  `testing` / `supported` / `refuted` from the evidence links. Incident Chat,
  consolidation and retrieval come in M5–M7.

### Not implemented

- Incident management (anomaly → incident transition).
- Use of memory by JULI's chat: Incident Chat, consolidation into knowledge and
  retrieval (memory steps M5–M7).
- Outcome evaluation and knowledge extraction.
- Action tools and the Risk Analyzer (human approval of HIGH / CRITICAL actions).
- Diagnostic planner.

## Requirements

- Linux. PSI needs a kernel with `/proc/pressure/*`; without it PSI is reported
  as unavailable.
- Python 3.10 or newer (developed with 3.12).
- [Ollama](https://ollama.com) — only for `chat` and the dashboard chat panel.

## Installation

```bash
git clone <repository-url> juli
cd juli
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt        # runtime only
.venv/bin/pip install -r requirements-dev.txt    # runtime + pytest
.venv/bin/python main.py init-db
```

`init-db` creates the database (default `data/juli.db`) or migrates it to the
current schema version, and is safe to run repeatedly. `collect`, `analyze`,
`chat` and the dashboard also apply it on start.

## Ollama

```bash
ollama pull qwen3.5:4b
ollama list
```

The default model is `qwen3.5:4b`; set `JULI_OLLAMA_MODEL` to use another one.
JULI always sends `think` explicitly and defaults to `think=false`: thinking
models such as Qwen 3.5 otherwise reason by default, which in local tests made
answers several times slower. Set `JULI_OLLAMA_THINK=true` to enable reasoning
for a model that supports it.

## Commands

Run from the repository root:

```bash
.venv/bin/python main.py init-db                 # create or migrate the schema, print the version
.venv/bin/python main.py collect                 # collect snapshots every 10 s until Ctrl+C
.venv/bin/python main.py collect --interval 5    # custom interval in seconds
.venv/bin/python main.py collect --once         # one snapshot, then exit (used by the systemd timer)
.venv/bin/python main.py analyze                 # one monitoring cycle, short summary
.venv/bin/python main.py analyze --context       # the exact monitoring context sent to the model
.venv/bin/python main.py chat                    # terminal chat with the local model
```

In `chat`: `/context` shows the last context sent to the model, `/clear`
forgets the conversation, `/exit` quits.

### Incidents

```bash
.venv/bin/python main.py incident open "Disk almost full" --symptom "The disk is almost full"
.venv/bin/python main.py incident start <id>          # open -> investigating
.venv/bin/python main.py incident list [--status open|investigating|resolved|unresolved]
.venv/bin/python main.py incident show <id>           # incident, observations, hypotheses, events
.venv/bin/python main.py incident close <id> --resolved --summary "Old journal logs removed"
.venv/bin/python main.py incident close <id> --unresolved --summary "Cause not found"
.venv/bin/python main.py incident reopen <id> --reason "The disk filled up again"
```

Inside an incident under investigation you can run read checks (memory step M3):

```bash
.venv/bin/python main.py incident check <id> get_disk_usage
.venv/bin/python main.py incident check <id> get_process_info --param pid=1234 --no-payload
.venv/bin/python main.py incident check <id> list_top_processes --param limit=5 --param sort_by=cpu
.venv/bin/python main.py incident check <id> get_disk_usage --hypothesis <hyp_id>
```

`check` runs one **read** tool from the Tool Registry and records a diagnostic
action, the tool result and, for a `success` / `partial` result, evidence with
a deterministic summary. The action is initiated by you (`user`); the Tool
Layer (`rule`) runs it and writes the rest. Stored tool output is sanitized
(your home directory -> `~`, any other `/home/<name>` -> `/home/<user>`, your
user name -> `<user>`) and limited to 64 KiB. An `error` result fails the
action (exit code 1) and is not evidence. With `--hypothesis`, a check that
yields evidence moves a `proposed` hypothesis to `testing`; it never links the
evidence itself.

Hypotheses and evidence links (memory step M4):

```bash
.venv/bin/python main.py incident hypothesis add <id> "Journal logs fill the disk"   # English
.venv/bin/python main.py incident hypothesis list <id>
.venv/bin/python main.py incident link <evidence> supports <hypothesis> --reason "20 yes processes at 99% CPU"
.venv/bin/python main.py incident link <evidence> contradicts <hypothesis> --reason "ollama is at 0% CPU"
.venv/bin/python main.py incident link refute <relation> --reason "Measured the wrong disk"
.venv/bin/python main.py incident hypothesis conclude <hypothesis> inconclusive --reason TEXT
.venv/bin/python main.py incident hypothesis retest <hypothesis> --reason TEXT
```

You link evidence; the rules (actor `rule`) then set the status from the live
(not refuted) links: tool evidence that only supports -> `supported`; only
contradicts -> `refuted`; both -> stays `testing` ("conflicting evidence",
resolved by you or new evidence); contradicting evidence that is not from a
tool blocks `supported` but does not refute. A supported / refuted /
inconclusive hypothesis moves again only after a new link or your `retest`.
Every status change is journaled with a reason naming the evidence and link.
`--reason` is required for every link: your reasoning is shown as `why:` under
the link in `incident show` (it is stored in the event journal).

Monitoring data as observations (memory step M4.1):

```bash
.venv/bin/python main.py incident observe <id> --snapshot latest      # or a snapshot id
.venv/bin/python main.py incident observe <id> --anomalies [--dry-run]
```

`--snapshot` adds the CPU, memory and disk usage of one stored snapshot;
`--anomalies` adds every persistent series and the latest threshold anomaly
per metric from the recent monitoring window. Observations (source `snapshot`)
describe the symptom; they are not evidence and do not change hypotheses.
Ids accept unique prefixes (8+ characters after `hyp_`, `ev_`, `rel_`).

`<id>` is the full id or a unique prefix of at least 8 characters after
`inc_` (for example `inc_48cfb117` or `48cfb117`). Allowed transitions:
`open -> investigating -> resolved | unresolved`, and `reopen` from `resolved`
or `unresolved` back to `investigating`. `open` stores the host context
(hostname, OS, kernel, architecture, Python, JULI and schema versions).

Monitoring data is **fresh** only if the newest snapshot is younger than
3 × the collector interval (30 s by default). Otherwise `analyze` reports
`stale` or `no_data`, and the model is told that the current state is unknown.
Keep `collect` running in another terminal, or use the systemd timer below,
to get fresh results.

### Background collection (systemd user timer)

`deploy/systemd/` holds a user timer that runs `main.py collect --once` every
10 s while you are logged in (linger is not enabled, so nothing is collected
after logout or during suspend; the analysis reports such gaps).

```bash
cp deploy/systemd/juli-collector.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now juli-collector.timer     # start, and again after each login
systemctl --user disable --now juli-collector.timer    # stop
journalctl --user -u juli-collector.service -f         # logs
```

Do not run `main.py collect` by hand while the timer is active: snapshots
would be written twice. Details: `docs/collector_service_report.md`.

## Dashboard

```bash
.venv/bin/python -m streamlit run app/dashboard.py
```

Run it from the repository root with `python -m streamlit`, not with the plain
`streamlit` executable: `streamlit run` adds only `app/` to `sys.path`, and the
`app` package is not found.

### Memory Map (page "memory")

The second page of the dashboard is the **Memory Map** (decision D7): a
read-only board of JULI's memory. It opens the database with `mode=ro` and never
writes, migrates or creates it.

- **Sidebar:** incidents with search (title, symptom, hypotheses, evidence) and
  filters (status, period, newest / oldest, "has refuted", "has conflicting
  evidence", tool); each row shows `✓ supported ✗ refuted ? open` counters.
- **Graph:** incident, observations (several as one group, e.g.
  `Спостереження (8): CPU 100% → 1.9%`), hypotheses (hexagons coloured by
  status), checks, tool results, evidence (notes), green `supports` / wine-red
  `contradicts` links with `why:`, and who made each step (user / rule / llm,
  from the journal). Vertical layout (larger) or horizontal (as in the article).
- **Replay:** a slider over the journal; the graph is rebuilt step by step with
  the statuses of that moment.
- **Details:** hypotheses, checks, evidence, every observation, the journal.
- **Hypothesis search** across incidents, e.g. `Ollama` → every incident with
  such a hypothesis and its status.

Export the same graph for a paper (read-only too):

```bash
.venv/bin/python main.py memory graph <incident> --out memory.png      # or .svg / .dot
.venv/bin/python main.py memory graph <incident> --out memory.svg --lang en --step 12
```

`.svg` / `.png` need Graphviz (`sudo apt install graphviz`); `.dot` works
without it. The page needs no extra Python packages: Streamlit renders the DOT
with its built-in Graphviz (WebAssembly, local).

## Colours

All colours come from `app/palette.py` (the JULI UI brief 2: eight colours,
`#280003 #2D1513 #322A23 #3B5443 #89977A #D7D9B1 #D1D49B #CACF85`); the
Streamlit theme in `.streamlit/config.toml` mirrors it, so run Streamlit from the
repository root. Hypothesis statuses look the same everywhere, always with their
mark: supported ✓ `#3B5443`, testing ? `#CACF85`, refuted ✗ `#280003`. Where a
brief colour would be below WCAG 4.5:1 for a role, another colour of the same
eight takes it (`docs/ui_palette_report.md`).

## Desktop app (window "JULI")

A native window (pywebview with Qt / PySide6) that starts the dashboard in the
background on `127.0.0.1` and shows it inside; closing the window stops it.
Only one copy runs at a time.

```bash
.venv/bin/pip install -r requirements-desktop.txt   # once (~680 MB in .venv)
deploy/desktop/install.sh                           # menu entry for this user (no sudo)
.venv/bin/python -m app.desktop                     # or: Activities -> "JULI"
deploy/desktop/uninstall.sh                         # remove the menu entry
```

The icon is one file, `assets/icons/juli.svg`: the menu entry points to it by
absolute path and the window loads it at start, so replacing that file changes
the icon (the menu refreshes after the next login). The start page "JULI
запускається…" plays `assets/icons/juli-anim.svg` once (about 2 s; the flower
stays) and falls back to `juli.svg` without it. Logs:
`~/.local/state/juli/desktop.log`. Layers: `app/desktop/server.py` (no GUI)
runs the dashboard, `app/desktop/shell_webview.py` is the replaceable window,
and `app/memory/map/views.py` holds what the Memory Map shows without any UI
toolkit, ready for a later native Qt UI.

## Tests

```bash
.venv/bin/python -m pytest -q
```

Run from the repository root. Database tests use temporary databases; a test
run does not modify `data/juli.db`.

## Configuration

All settings are environment variables, read when used. Invalid values raise
an error that names the variable.

| Variable | Default | Meaning |
|---|---|---|
| `JULI_DB_PATH` | `<repo>/data/juli.db` | SQLite database path; a relative path is resolved against the current directory |
| `JULI_COLLECTOR_INTERVAL_SECONDS` | `10` | Collector interval, positive integer; also sets the freshness limit (3 ×) |
| `JULI_RECENT_WINDOW_MINUTES` | `15` | Length of the "recent" monitoring window, positive number |
| `JULI_MONITORING_CONTEXT_MAX_CHARS` | `4000` | Size limit of the monitoring context for the model, positive integer |
| `JULI_OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama URL (http or https) |
| `JULI_OLLAMA_MODEL` | `qwen3.5:4b` | Ollama model name |
| `JULI_OLLAMA_TIMEOUT_SECONDS` | `120` | Request timeout, positive number |
| `JULI_OLLAMA_THINK` | `false` | Model reasoning: `true/false`, `1/0`, `yes/no` |
| `JULI_OLLAMA_NUM_CTX` | `16384` | Context window in tokens, integer ≥ 2048 |
| `JULI_OLLAMA_TEMPERATURE` | `0.2` | Sampling temperature, 0 to 2 |
| `JULI_OLLAMA_SEED` | not set | Integer seed for reproducible runs |

Example with a separate test database:

```bash
JULI_DB_PATH=/tmp/juli-test.db .venv/bin/python main.py collect --interval 5
```

## Project layout

```text
main.py                 CLI entry point
app/config.py           JULI_* configuration
app/core/               database schema/migrations and Collector
app/tools/              read-only tools and the tool registry
app/models/             Observation model
app/monitoring/         history reader, anomaly, temporal, PSI, significance, analysis service
app/agent/              Agent Core and Context Builder
app/llm/                LLM interface and the Ollama provider
app/memory/             memory data model v1: models, transitions, repository (M1)
app/dashboard.py        Streamlit dashboard
dataset_collection/     standalone dataset collection / sanitization / validation scripts
tests/                  pytest suite
docs/                   stage and task plans
```

## Data

`data/*.db` and database backups (`data/juli.db.backup-YYYYMMDD`) are not
tracked by git.
