# UI-1a report: the "living bloom" frame

Spec: `docs/JULI_UI_spec_v2_living_bloom.md`; plan: `docs/ui1a_plan.md`.
The mockup (`JULI_concept_living_bloom.png`) has not arrived yet. This phase follows the spec,
and will be compared with the mockup once it arrives.

## What is built

- **Frame** (`app/ui/frame.py`, router `app/dashboard.py`):
  - navigation strip (WINE, 76 px) with round items;
  - the not-ready "Справи" and "Налаштування" are muted dashed circles;
  - canvas (FOREST + CREAM 6 % glow);
  - JULI column (BROWN, 420 px) on the home page.
- **Home** (`app/pages/home.py`):
  - a status line with the live dot;
  - one sentence about the system (`app/ui/headline.py`);
  - a five-circle bloom (`app/ui/bloom_svg.py`): CPU, memory, disk, CPU pressure (PSI), network.
  - The bloom refreshes every 10 s in an `st.fragment`, so the chat is not re-run.
  - A changed circle grows/shrinks once over 0.8 s (CSS keyframes from the previous value); `prefers-reduced-motion` turns this off.
- **Unknown values are never shown as zero:**
  - stale or missing snapshots → dashed outline + "немає даних";
  - the first network reading → "вимірюю".
- **Ordinary JULI chat** in the right column:
  - answers from monitoring data only and writes nothing to memory (D6);
  - the "думання" toggle sets `think` for each request;
  - "очистити" clears the chat.
- **New read tool `get_network_io`** (category Network, psutil, loopback excluded):
  - the rate is computed in program memory from two readings (`NetworkMeter`) and normalised to the link speed, or to the 15-minute peak (floor 1 MiB/s) when the speed is unknown (Wi-Fi);
  - no database change.
- **Palette roles** for UI-1 in `app/palette.py`; `.streamlit/config.toml` is now a dark theme over the same eight colours:
  - CREAM at 6 % replaces `#46634f`;
  - muted text is reduced by opacity, size and weight while keeping ≥ 4.5:1 after blending.
- **Local fonts** in `app/static/fonts/`, each with its OFL licence:
  - Unbounded (variable) and IBM Plex Sans 400/500;
  - served by Streamlit static serving; nothing is fetched from the internet.
- **Memory Map** stays on a light paper field (CREAM) with the old graph colours and ✓ ? ✗.
- **Monitoring page**: the chart is on the same light field.

## Deviations / notes

- Pressure and network are live readings (PSI, counters), so they stay visible when snapshots are stale; CPU/memory/disk are shown as unknown then.
- Fonts are TTF, not WOFF2, so the tests can check Cyrillic coverage without extra packages.
- The desktop window was not re-screenshotted; it shows the same Streamlit pages.

## Screenshots (`docs/figures/ui/`)

| file | state |
| --- | --- |
| `ui1a_home_calm.png` | home, real data, calm |
| `ui1a_home_cpu.png` | temporary DB, CPU ≥ 97 % for 50 s |
| `ui1a_home_stale.png` | temporary DB, last snapshot 13 min old |
| `ui1a_bloom_change.png` | two frames of the CPU circle growing 5 → 95 % |
| `ui1a_memory.png`, `ui1a_monitoring.png` | the other pages in the new frame |

## Tests

New tests:

- `test_ui_bloom.py`: vitals, headline, SVG, network meter;
- `test_fonts.py`: local URLs, OFL, Cyrillic in cmap;
- `test_home_page.py`: AppTest with a fake LLM; think, clear, no memory writes, router.

Extended or rewritten:

- network tool and summary tests;
- the per-request `think`;
- palette roles and theme tests.

Result: `.venv/bin/python -m pytest -q` → 853 passed, 47 subtests passed.
