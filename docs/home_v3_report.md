# Home v3: «Розмова + граф пам'яті» (2026-12-09)

The home page replaces the UI-1a "living bloom" (`app/ui/bloom_svg.py` and its tests are
deleted). Brand and palette: `docs/brand_report.md`.

## What is on the page

- **Header (all three pages)** `app/ui/frame.py`: the J mark + «JULI», the links Головна ·
  Моніторинг · Пам'ять, a small gear on the right for Налаштування («з'являться згодом»).
  The mark turns into the alert mark while an anomaly is active.
- **Left panel** (`min(32%, 410px)`, `app/pages/home.py`, `app/ui/home_style.py`), switch
  «Розмова | Справи N» (N = open + investigating cases, gold):
  - Розмова: the ordinary JULI chat (Agent Core, never writes to memory), the status line
    «Стежу за системою · N с тому», three hint questions, a round gold send button.
  - Справи: open cases (a gold frame when a hypothesis is being tested), «+ Відкрити нову
    справу» (title + symptom → `MemoryRepository.open_incident(actor="user",
    opened_by="user")`, as the CLI), «Закриті справи — на сторінці «Пам'ять»».
  - A case: «← усі справи», title, status, symptom and a read-only chronology
    (observations, hypotheses, checks, results, evidence as «доказ · <tool>: <short> —
    підтримує/спростовує гіпотезу «…»»). No input field: «Розмова у справі з'явиться в
    наступному етапі» (the case chat is M5).
- **Memory graph** (`app/ui/home_graph/`, an `st.components.v2` component): the J mark in
  the centre with a breathing gold dot, up to 6 cards (testing first, then supported,
  knowledge, refuted…), tilted ±2–4° (fixed per card), orthogonal branches with rounded
  corners that never cross a card or the mark (tested for 1–6 cards). Captions in plain
  words: «підтвердило правило · 8 грудня», «ви спростували · 8 грудня», «перевіряється з 8
  грудня». The same statement in several cases is one card «×2 · 2 справи»; a click opens
  the newest case. An open case: its card gold, the others dimmed. Empty memory: three hints.
  Card logic: `app/memory/home_view.py` (UI-free); geometry: `app/ui/home_graph/layout.py`.
- **Strip**: CPU, memory, disk, network as mini iso icons; a value above its threshold is
  gold; «Моніторинг →». Values come from the same reading as the monitoring page
  (`app/ui/live.py`: one cached `run_monitoring_cycle()`, TTL 5 s), no separate cycle.

Memory is only read on render (`MemoryReader`); the only write is the user's «Відкрити
справу».

## One refresh, paused when not seen

The page has one refresh every 10 s: the graph's JS asks Python for new data (a trigger
that reruns only the graph fragment). The same data set the header logo (alert mark) and
the status line, so the logo's own 10 s fragment is not used on the home page (it stays on
Моніторинг and Пам'ять). While the page is hidden or the window minimized there is no
refresh and no motion; on return, one refresh at once. Checked in the desktop window
(Qt WebEngine, offscreen) with a scratch database fed every 5 s: requests at 1, 11, 21,
31 s; none during 30 s minimized; one 0 s after restore; the logo switched to the alert
mark at the next refresh after CPU went to 99 %, without reloading the image element.

## CPU

Method: the desktop window (QWebEngineView, 1400×900) + the dashboard server, all child
processes (`QtWebEngineProcess`, Streamlit) summed with psutil over 60 s after 15 s of
warm-up, % of one core, home page on a copy of the demo database. Two runs each.

| state | before (2 fragments × 10 s) | after (1 refresh, paused) |
|---|---|---|
| visible, breathing | 9.5 / 9.7 % | 7.2 / 7.0 % |
| visible, no motion (`JULI_REDUCE_MOTION=1`) | 6.3 / 6.1 % | 2.4 / 2.2 % |
| minimized | 3.1 / 4.1 % | 0.9 / 0.7 % |

The breathing alone costs ≈ 3–5 % (budget 5 %): 4 fps, quantized to 6 steps so most ticks
draw nothing (before quantizing: 8 fps, ≈ 8 %). prefers-reduced-motion or
`JULI_REDUCE_MOTION` stops it.

## Tests

`tests/test_home_v3.py` (card style per status, testing priority and the 6-card limit,
duplicates, empty memory → hints, case counter, selection/dimming, captions, chronology,
branch geometry, contrast ≥ 4.5:1 on every card fill incl. dimmed and refuted, no external
URLs and only brand colours, no CSS animation, the single refresh) and
`tests/test_home_page.py` (AppTest: panel states, hints, new case on a temporary database,
case chronology without a chat field, router header). Full suite: 964 passed, 47 subtests.

Screenshots: `docs/figures/home_v3/` (`home_chat`, `home_cases`, `home_case`, `empty_home`).

## Notes

- There was never a separate «Справи» page (only a placeholder); closed cases, search and
  filters are on «Пам'ять».
- Statements of observations, hypotheses and knowledge must be English (memory model);
  case titles and symptoms may be in any language.
- Known, not changed: opening `/monitoring` directly on a cold server bypasses the router
  and shows Streamlit's own page list.
