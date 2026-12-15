# JULI Project Instructions

## Project concept

JULI is a local AI-assisted Linux system administration and diagnostic agent.

Core principles:

- Observe → Understand → Act.
- Use a local-first architecture.
- Guide diagnostics with evidence.
- Execute tools deterministically.
- Do not give the LLM unrestricted shell access.
- Require human approval for dangerous operations.
- An anomaly is not automatically an incident.
- Semantic similarity does not prove causality.
- Executing an action does not prove successful resolution.

## Approved architecture

The main workflow is:

Linux System → Tool Layer → Monitoring → System State → Observation → Anomaly Detection → Significance Evaluation → Incident → Agent Core → Diagnostic Planner → Outcome → Evaluation → Knowledge Extraction → Long-term Memory.

### Tool Layer

The seven tool categories are System, Processes, Services, Network, Containers, Filesystem, and Logs. Read Tools and Action Tools must remain separated.

### Monitoring

Monitoring may use threshold-based detection, baseline-based detection, temporal analysis, Linux PSI, the USE Method, and Google SRE Four Golden Signals where reliable data sources exist. Never fabricate missing monitoring metrics.

### Memory

The approved memory workflow is:

Incident → Contextual Memory → Outcome → Evaluation → Knowledge Extraction → Long-term Memory.

### Risk Analyzer

Evaluate impact, reversibility, privileges, affected services, dependencies, and potential downtime. HIGH and CRITICAL operations require human approval.

## Research direction

Scientific article: **“Memory Mechanisms in LLM-Based Agents: Retrieval, Reconstruction, and Long-Term Reasoning.”**

Candidate scientific contributions:

1. Evidence-guided reconstruction of previous diagnostic experiences.
2. Controlled incident-to-knowledge transition with evaluation and a quality gate.
3. Separation of semantic similarity, evidence, and causality.
4. Evaluation of memory by diagnostic outcomes rather than retrieval quality alone.

## Implementation status

Snapshot after Stage 0, memory steps M1–M5b, the Memory Map, the desktop app, the Collector timer, the brand, Home v3 and the data privacy layers incl. database encryption (updated 2026-12-13; M5a and M5b added 2026-12-14). This is a snapshot, not a guarantee about the current checkout; inspect the code before relying on it. Never assume an architectural specification means a component is implemented. Test status must be verified by running the tests when appropriate.

Implemented:

- Read-only tools with a unified result (`make_tool_result`; `success` / `partial` / `error`, `data=None` on error): CPU, memory, disk, aggregated system state (`partial` when one part fails), Linux PSI, process list, top processes by CPU (measured over 1 s) or memory, process info (CPU measured over 1 s).
- Tool registry with 9 read-only tools (incl. `get_network_io`, Network category) (metadata may declare `choices`, `minimum`, `maximum` for parameters).
- SQLite snapshot Collector; a failed cycle is logged and skipped, snapshots are written only on full success.
- Central configuration (`app/config.py`, `app/llm/config.py`) through `JULI_*` environment variables.
- Schema versioning: `ensure_schema()` with `PRAGMA user_version`, migration 1 = `system_snapshots`.
- CLI entry point `main.py`: `init-db`, `collect [--interval N | --once]`, `analyze`, `analyze --context`, `chat`.
- Observation model and history reader.
- Threshold anomaly detection and temporal analysis (persistent series).
- PSI parsing and PSI observations in the monitoring cycle.
- Deterministic significance evaluation (evidence profiles, no severity assignment).
- Monitoring analysis service with data-quality issues, freshness (`fresh` / `stale` / `no_data`) and current / recent / historical sections.
- Context Builder: compact monitoring context for the LLM with a character limit.
- Agent Core with a local Ollama provider (`qwen3.5:4b` by default, explicit `think`, `num_ctx`, `temperature`, `seed`, token usage).
- Streamlit dashboard: `app/dashboard.py` is a router of three pages, Головна (`app/views/home.py`, Home v3 below), Моніторинг (`app/views/monitoring.py`: horizon and five live isometric components, `app/ui/iso/`) and Пам'ять, the **Memory Map** page `app/views/memory.py` (decision D7, read-only `mode=ro`): page v2 (`docs/memory_page_v2_spec.md`, 2026-12-14): three HUD columns (incident list + "what to check next", the case's ring graph, node details + Replay + memory journal), totals / filters / export at the bottom; the rings are laid out by `app/memory/map/rings.py` (pure, deterministic, cause chain) and drawn as one SVG tree by `rings_scene.py` (dark and paper themes; the same tree for the screen and the `.svg` export) in the component `app/ui/memory_rings/` (DOM only via createElementNS / textContent, trigger `select`); page CSS in `app/ui/memory_style.py`; status marks are SVG shapes from `app/memory/map/icons.py` (never font glyphs; `st.html` strips `<svg>`, so HTML and labels use its `data:` images); record ids are shown as `H1` / `A1` / `E1` through `views.shorten`, full ids only in the node's full data; cross-incident hypothesis search. Graph code: `app/memory/map/` (`reader`, `graph`, `dot`, `style`, `rings`, `rings_scene`, `views`); `.dot` export unchanged; export `main.py memory graph <incident> --out .svg|.png|.dot` (needs the `dot` program for svg/png).
- Home v3 (`docs/home_v3_report.md`, 2026-12-09; replaces the UI-1a bloom): a header on all pages (`app/ui/frame.py`: J mark, Головна · Моніторинг · Пам'ять, settings gear), a left panel «Розмова | Інциденти N» (ordinary JULI chat with no memory writes; open incidents; «+ Відкрити новий інцидент» → `MemoryRepository.open_incident(opened_by="user")`; an incident's chronology, its actions and the incident chat, M5b) and a memory graph component (`app/ui/home_graph/`, card logic in `app/memory/home_view.py`) with a strip of values from the shared cached monitoring reading `app/ui/live.py`. One 10 s refresh driven by the graph's JS, paused while hidden or minimized. Local OFL fonts in `app/static/fonts/`; pages `app/views/home|monitoring|memory.py` behind `app/dashboard.py` (router; no `pages/` folder, so every direct URL gets the header). Base text 17 px.
- Dataset collection, sanitization, and validation utilities.
- Dependencies pinned in `requirements.txt` / `requirements-dev.txt` / `requirements-desktop.txt` (pywebview 6.2.1 + PySide6 6.12.0); README.
- UI palette (brand 2026-12-09, honey gold `#F0C844` / `#D9AC2A`, `docs/brand_report.md`, `docs/design_honey_report.md`): only the ten brand colours, defined once in `app/palette.py` (WCAG-checked roles, status badges with ✓ ? ✗); Streamlit theme `.streamlit/config.toml` mirrors it (tested). The brief-2 palette (`docs/ui_palette_report.md`) is superseded.
- Desktop app `python -m app.desktop`: native window "JULI" (pywebview, Qt backend) that runs the dashboard as a background process on 127.0.0.1 (`app/desktop/server.py`, no GUI imports) and stops it when the window closes; single instance; menu entry via `deploy/desktop/install.sh` (user-level); icon: the J mark without a background (`docs/design/brand/`; `assets/icons/juli.svg`, transparent PNGs in `assets/icons/png/` from `deploy/desktop/render_icons.py` (16–32 px and the favicon from the small mark `juli-small.svg`), installed into the user's hicolor theme as `juli`); the navigation logo turns into `juli-alert.svg` during an active anomaly; the start page plays `juli-start-anim.html` once and fades into the dashboard. The S4 flower is archived in `docs/design/archive/`. UI-free Memory Map view logic lives in `app/memory/map/views.py`.
- Memory step M1 (`docs/MEMORY_DATA_MODEL_v1.md`, `app/memory/`): schema version 2 (nine tables, automatic pre-migration backup), dataclass models, and a repository that enforces invariants 1–7 as guards (allowed transitions, actor rights, evidence conditions) and journals every change in `memory_events`.
- Memory step M2: `main.py incident open / start / list / show / close / reopen` (actor `user`, host context collected automatically).
- Memory step M3: `main.py incident check <id> <tool> [--param k=v] [--hypothesis <id>]` runs one read tool for an incident under investigation and records diagnostic action (initiator `user`) -> tool result -> evidence (actor `rule`, deterministic summary; none for an `error` result). Stored tool output is sanitized (`app/memory/sanitize.py`: own home -> `~`, other `/home/<name>` -> `/home/<user>`, user name -> `<user>`) before the 64 KiB limit. Evidence from a tool result requires an action of the same incident.
- Memory step M4: `incident hypothesis add / list / conclude <hyp> inconclusive / retest` and `incident link <ev> supports|contradicts <hyp>` / `incident link refute <rel>` (all actor `user`). Hypothesis rules (`app/memory/hypothesis_rules.py`, actor `rule`, applied in the same transaction as the link): live tool supports only -> `supported`; tool contradicts only -> `refuted`; both -> `testing` (conflict); non-tool contradicts -> `testing`; memory-origin hypotheses need a new check (C10). Final hypotheses move back only after a new link or the user's retest (C11). `check --hypothesis` moves `proposed -> testing` when it yields evidence. LLM-created links cannot drive the rules.
- Memory step M4.1: `list_top_processes` tool; `get_process_info` measures CPU over 1 s; `incident observe <id> --snapshot latest|<id> | --anomalies [--dry-run]` imports monitoring data as observations (`source_type = snapshot`, actor `rule`; not evidence); `incident link` requires `--reason`, kept in `memory_events` and shown as `why:` in `incident show`.
- Data privacy (2026-12-13, README «Data and privacy»): the dashboard listens on 127.0.0.1 only, no telemetry; a data folder / database files created by JULI get modes 0700 / 0600 (`app/core/files.py`); tools never return command lines, environment, executable paths or process owners (tested); every free-text and JSON field written to memory is sanitized on write (`~`, `/home/<user>`, `<user>`, host name stored as `<host>`; older records are not rewritten: the journal is immutable).
- Improvements 1 (packages 1 + 2 of `docs/improvements_visual_2026-12-15.md`; `docs/improvements_1_report.md`, 2026-12-15): **schema version 4** = `incidents.opened_by_mistake` (0/1, CHECK: only with `unresolved`); `MemoryRepository.close_as_mistake` (actor `user`, reason required, from `open` or `investigating`; journal reason `OPENED BY MISTAKE: …`; pending proposals expire; reopening clears the mark; nothing is deleted). Such incidents are left out of the Home lists, counter and graph, hypothesis search, the confirmed-memory count and `proposal_stats()` over all incidents (`excluded_mistakes` counts them); `MemoryReader.incident_summaries(mistakes=True)` and the Memory page filter show them. Home: the action of each status in every row of the list, closed incidents folded, one form at a time (`home_form`). Migration backups are verified by content (`table_digests`), not only by row counts. Interface words: `app/i18n/` (`uk.py`, `en.py`, same keys, tested; `Translator` passed as `tr`, pages take it from `app/ui/lang.py`); the term is «інцидент», never «справа». Home uses it fully, Memory partly, the rest in package 5. Monitoring and Home stack into one column on half a screen (container query / media query); the window's minimum is 720 px. `deploy/demo/window.sh` opens the window of a checkout on a demo database outside `data/`.
- Retention (`app/core/retention.py`, `main.py maintenance [--dry-run]`, `deploy/systemd/juli-maintenance.*`): deletes snapshots older than `JULI_SNAPSHOT_RETENTION_DAYS` (except those memory refers to) and backups beyond `JULI_BACKUP_KEEP`; both `0` = off by default; the maintenance timer is not installed; memory tables are never touched.
- Database encryption (SQLCipher 4.12 via `sqlcipher3-binary` 0.6.0; `docs/db_encryption_report.md`): `JULI_DB_ENCRYPTION=on|off` (default off). `app/core/db_driver.py` is the only place that opens SQLite (static test: no `sqlite3.connect` / `Row` / `Cursor` / error classes / `isinstance(..., sqlite3...)` elsewhere; use `db_driver.row_factory()` and `db_driver.ERRORS` etc.); it checks the file signature (on + plaintext or off + encrypted is refused; no key creates no file). Raw 32-byte key in the GNOME keyring via `secret-tool` (`app/core/keystore.py`, stdin/stdout only, asked on every connection). `main.py db status | encrypt | decrypt | rekey | restore-key | encrypt-backups`, all with content-verified copies; none deletes a file. Nine test suites run in plain and encrypted mode (`db_mode` fixture, `BOTH_DB_MODES`).

Partially implemented:

- Tool Layer: tools exist for 3 of the 7 categories (System, Processes, Network: `get_network_io`). Services (empty package), Containers, Filesystem, and Logs have no tools. Read and Action Tools are separated only because no Action Tools exist yet.
- Monitoring: threshold and temporal analysis plus PSI. Baseline-based detection, the USE Method, and the Four Golden Signals are not implemented. PSI is read live and not stored in snapshots.
- Agent Core orchestration: conversation over the monitoring context only. The LLM cannot call tools; there is no Diagnostic Planner.
- Collector operation: manual `main.py collect`, or the systemd user timer in `deploy/systemd/` (`collect --once` every 10 s, only while the user is logged in; no linger). The timer is installed and enabled by the user.

Not implemented:

- Incident Management (Significance Evaluation → Incident).
- Memory step M5a (`docs/memory_m5_spec.md`, `docs/memory_m5a_report.md`, 2026-12-14): schema version 3 (`incident_messages`, `llm_proposals` = the proposal journal C16, `translations` created for M5c, `hypotheses.claim`). `app/memory/claims.py` (top_process / resource_above), `app/memory/consistency.py` (consistency guard in `_insert_relation`: no path writes an inconsistent evidence link; only the user overrides via `link_evidence(override=True)`, event reason `OVERRIDE: …`), `app/memory/proposals.py` (schema, aliases, validation), repository `add_message` / `record_turn` / `accept_proposal` / `reject_proposal` / `_expire_pending` (on close, same transaction) / `proposal_stats`; `propose_hypothesis` requires an investigating incident (K5); closing needs a summary and reopening a reason in the repository. `app/agent/incident_context.py`, `app/agent/incident_chat.py` (`think=False`, Ollama `format` = per-kind schema with the read tools as enum, `JULI_INCIDENT_NUM_PREDICT`). CLI `incident chat / proposals [--all] [--stats] / accept / reject`, `hypothesis add --claim`, `link --override`. The LLM only proposes; the user accepts.
- Memory step M5b (`docs/memory_m5b_report.md`, 2026-12-14): the case panel on Home has the actions of its status (start / close with summary and an optional supported root cause / reopen with a reason; the column is 40 % wide for a case) and, while investigating, the incident chat: history and proposal cards are read from the database on every run (`home_view.chat_items`, `proposal_card`, `case_actions`), `IncidentChat.handle` stores the turn before anything is shown, buttons are idempotent (`ProposalDecided`). Consistency badges reuse `palette.HYPOTHESIS_STYLE`. Read tools have a `returns` line in the registry; the incident context lists it and `NOT_MEASURED`.
- Memory steps M5c–M7 (not started; M5c, translations, is next): translations (M5c), Evaluation and Consolidation (M6), retrieval (M7). The M1 repository already has low-level methods for them (`create_knowledge`, `list_recommendable_knowledge`, …); the general chat does not write to memory.
- Outcome, Evaluation, and Knowledge Extraction.
- Action Tools and the Risk Analyzer (human approval for HIGH / CRITICAL operations).
- Diagnostic Planner.

Tests: `.venv/bin/python -m pytest -q` → 1930 passed, 2 skipped, 47 subtests passed (run on 2026-12-15). The skipped test migrates a copy of the real database, which tests cannot do once it is encrypted (they never use the real key).

Real database `data/juli.db` (2026-12-13, read only): **encrypted** with SQLCipher since 2026-12-13 (`JULI_DB_ENCRYPTION=on` in `~/.config/environment.d/juli.conf`; the key was rotated with `db rekey` after an exposure; current key in the keyring and the user's password manager); schema version 2; the Collector timer is enabled since 2026-12-08 (snapshots grow by ~8640 a day; 5803 on 2026-12-13); memory tables hold 4 incidents and 44 events. `data/` also holds four **plaintext** database files (`juli.db.backup-20261103`, `juli.db.backup-20261107-v1`, `juli.db.backup-20261213-v2`, `juli.db.plaintext-20261213`) and three copies under **old keys** (`juli.db.backup-20261213-v2-150042`, `-150403`, `-150456`): until they are gone there is no protection against theft. They stay until the user decides (rule 14).

## Development rules

1. Inspect existing code before changing anything.
2. Work incrementally, one logical task at a time.
3. Explain proposed changes before implementing them.
4. Never delete or overwrite project data without approval.
5. Never modify the SQLite schema without explaining why and obtaining approval.
6. Do not give the LLM unrestricted shell access.
7. Keep tools deterministic and read-only by default.
8. Never fabricate missing monitoring metrics.
9. Add tests for new functionality.
10. Run relevant tests after implementation and report exact results.
11. Preserve approved architecture unless a change is explicitly discussed and approved.
12. Do not install packages without asking.
13. Do not commit or push to Git without approval.
14. Never delete anything in `data/` (database, backups, plaintext or old-key copies, snapshots), even unencrypted files, without Sofiia's explicit decision; JULI's own commands never delete there either.

## Development workflow

Work together step by step. Before implementing a feature:

1. Inspect related files.
2. Explain the current implementation.
3. Identify missing functionality.
4. Propose a minimal implementation plan.
5. Wait for approval.

After implementation, explain changed files, run relevant tests, report results, and update project documentation when appropriate.
