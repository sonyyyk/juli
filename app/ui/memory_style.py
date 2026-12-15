"""The Memory page v2 in the HUD style: corner brackets on the panels, a dotted grid
under the page, monospaced capital headings with letter spacing. Colours come from
``app.palette`` (contrast checked in the tests), fonts are the local ones of the app.

Streamlit widgets are styled through their keyed containers (``st.container(key=...)``
and widget keys give the class ``st-key-<key>``): every selector of this page is here.
"""

from html import escape

from app import palette
from app.i18n import UK
from app.memory.map import icons
from app.palette import rgba

BG, SURFACE, SURFACE2, BORDER = palette.BG, palette.SURFACE, palette.SURFACE2, palette.BORDER
DEEP, SAGE, LIGHT, TEXT, GOLD = (palette.GREEN_DEEP, palette.SAGE, palette.GREEN_LIGHT,
                                 palette.TEXT, palette.GOLD)
MONO = "'IBM Plex Mono', 'DejaVu Sans Mono', monospace"
CORNER = 10   # px: the arms of a panel's corner brackets
GRID = 24     # px: the step of the dotted grid

_corners = ",".join([f"linear-gradient({SAGE},{SAGE})"] * 8)
HUD = (f"background-color:{SURFACE};background-image:{_corners};background-repeat:no-repeat;"
       f"background-size:{CORNER}px 1px,1px {CORNER}px,{CORNER}px 1px,1px {CORNER}px,"
       f"{CORNER}px 1px,1px {CORNER}px,{CORNER}px 1px,1px {CORNER}px;"
       "background-position:0 0,0 0,100% 0,100% 0,0 100%,0 100%,100% 100%,100% 100%;")

CSS = f"""<style>
[data-testid="stApp"] {{ background-color: {BG};
  background-image: radial-gradient({BORDER} 1px, transparent 1px);
  background-size: {GRID}px {GRID}px; }}
[data-testid="stMainBlockContainer"] {{ max-width: 1480px; }}
.mr-h {{ font-family: {MONO}; font-weight: 500; font-size: 14px; letter-spacing: 2px;
  color: {LIGHT}; margin: 4px 0 6px; text-transform: uppercase; }}
.mr-icon {{ height: 0.85em; width: 0.85em; vertical-align: -0.06em; margin-right: 4px;
  display: inline-block; }}
.mr-mono {{ font-family: {MONO}; }}
[class*="st-key-mr-hud"] {{ {HUD} padding: 14px 16px; gap: 10px; }}
[class*="st-key-mr-hud"] [data-testid="stWidgetLabel"] p,
[class*="st-key-mr-bar"] [data-testid="stWidgetLabel"] p {{ font-family: {MONO};
  font-size: 13px; letter-spacing: 1px; color: {SAGE}; text-transform: uppercase; }}

/* the incident list: one button per case */
[class*="st-key-mr-case-"] button {{ justify-content: flex-start; text-align: left;
  background: {SURFACE}; border: 0; border-left: 3px solid {DEEP}; border-radius: 0;
  padding: 8px 4px 8px 10px; min-height: 52px; }}
[class*="st-key-mr-case-"] button > div,
[class*="st-key-mr-case-"] button [data-testid="stMarkdownContainer"] {{
  justify-content: flex-start; width: 100%; text-align: left; }}
[class*="st-key-mr-case-"] button p {{ white-space: pre-line; text-align: left;
  font-size: 14px; line-height: 1.4; }}
[class*="st-key-mr-case-"][class*="-open-"] button,
[class*="st-key-mr-case-"][class*="-investigating-"] button {{ border-left-color: {GOLD};
  background: {SURFACE2}; }}
[class*="st-key-mr-case-on-"] button {{ background: {DEEP}; border-left-color: {LIGHT}; }}
[class*="st-key-mr-case-"] button:hover {{ border-left-color: {GOLD}; }}

/* the mode switch */
[class*="st-key-mr-mode-"] button {{ font-family: {MONO}; font-size: 13px; letter-spacing: 1px;
  border-radius: 0; min-height: 40px; background: {SURFACE}; border: 1px solid {SAGE}; }}
[class*="st-key-mr-mode-on-"] button {{ background: {DEEP}; color: {TEXT}; }}
.st-key-mr-modes {{ justify-content: center; gap: 0; }}

/* step and other square buttons */
[class*="st-key-mr-step-"] button {{ min-width: 44px; min-height: 44px; border-radius: 0; }}
[class*="st-key-mr-go-"] button {{ border-radius: 0; background: {DEEP}; border: 0;
  min-height: 44px; }}
.st-key-mr-tables button {{ font-family: {MONO}; font-size: 13px; letter-spacing: 1px;
  border-radius: 0; }}

/* case head, chips, details, journal */
.mr-title {{ display: flex; align-items: center; gap: 14px; flex-wrap: wrap; margin: 4px 0; }}
.mr-title h1 {{ font-family: Unbounded, sans-serif; font-weight: 500; font-size: 22px;
  color: {LIGHT}; margin: 0; padding: 0; }}
.mr-badge {{ background: {DEEP}; padding: 4px 10px; font-size: 14px; color: {TEXT}; }}
.mr-badge.open, .mr-badge.investigating {{ background: {GOLD}; color: {BG}; }}
.mr-chips {{ display: flex; flex-wrap: wrap; gap: 8px; font-family: {MONO}; font-size: 13px; }}
.mr-chips span {{ padding: 3px 8px; border: 1px solid {SAGE}; color: {LIGHT}; }}
.mr-chips span.accent {{ border-color: {GOLD}; color: {GOLD}; }}
.mr-node-head {{ font-family: {MONO}; font-size: 13px; color: {GOLD}; }}
.mr-node-text {{ font-size: 15px; line-height: 1.4; color: {TEXT}; margin: 6px 0 8px;
  overflow-wrap: anywhere; }}
.mr-rows {{ display: flex; flex-direction: column; gap: 5px; font-family: {MONO};
  font-size: 13px; line-height: 1.4; color: {SAGE}; border-top: 1px solid {BORDER};
  padding-top: 8px; overflow-wrap: anywhere; }}
.mr-rows b {{ color: {LIGHT}; font-weight: 500; }}
.mr-rows .accent {{ color: {GOLD}; }}
.mr-journal {{ display: flex; flex-direction: column; gap: 8px; }}
.mr-entry {{ {HUD} padding: 9px 12px; border-left: 3px solid {DEEP}; }}
.mr-entry.accent {{ border-left-color: {GOLD}; }}
.mr-entry div {{ display: flex; justify-content: space-between; gap: 8px;
  font-family: {MONO}; font-size: 13px; color: {LIGHT}; }}
.mr-entry div span:last-child {{ color: {SAGE}; }}
.mr-entry.accent div span:first-child {{ color: {GOLD}; }}
.mr-entry p {{ margin: 3px 0 0; font-size: 13px; color: {SAGE}; overflow-wrap: anywhere; }}
.mr-check {{ font-size: 14px; color: {TEXT}; line-height: 1.4; }}
.mr-check small {{ display: block; font-family: {MONO}; font-size: 13px; color: {SAGE}; }}
.mr-note {{ font-size: 14px; color: {SAGE}; }}

/* Replay scale */
.mr-scale {{ position: relative; height: 12px; margin: 0 10px; }}
.mr-scale .mark {{ position: absolute; top: 2px; width: 8px; height: 8px; margin-left: -4px;
  background: {SAGE}; }}
.mr-scale .mark.llm {{ background: {LIGHT}; }}
.mr-scale .mark.user {{ background: {TEXT}; }}
.mr-scale .mark.later {{ background: {DEEP}; }}
.mr-caption {{ font-size: 13px; color: {SAGE}; line-height: 1.45; overflow-wrap: anywhere; }}

/* the bottom: totals and filters */
.mr-tiles {{ display: flex; flex-wrap: wrap; gap: 12px; }}
.mr-tile {{ {HUD} padding: 10px 16px; display: flex; align-items: baseline; gap: 10px; }}
.mr-tile.accent {{ background-color: {DEEP}; }}
.mr-tile b {{ font-family: Unbounded, sans-serif; font-weight: 500; font-size: 26px;
  color: {LIGHT}; }}
.mr-tile.gold b {{ color: {GOLD}; }}
.mr-tile span {{ font-family: {MONO}; font-size: 13px; line-height: 1.35; color: {SAGE};
  text-transform: uppercase; }}
.mr-tile.accent span {{ color: {LIGHT}; }}
.st-key-mr-bottom {{ border-top: 1px solid {BORDER}; padding-top: 16px; margin-top: 8px; }}
[class*="st-key-mr-export"] button {{ background: {GOLD}; color: {BG}; border: 0;
  border-radius: 0; font-family: {MONO}; font-size: 13px; letter-spacing: 1px; }}
</style>"""


def heading(text: str) -> str:
    return f'<h2 class="mr-h">{escape(text)}</h2>'


def title(text: str, badge: str, status: str) -> str:
    colour = BG if status in ("open", "investigating") else TEXT   # as the badge's text
    name = icons.OF_STATUS.get(status)
    icon = icons.html(name, colour) if name else ""
    return (f'<div class="mr-title"><h1>{escape(text)}</h1>'
            f'<span class="mr-badge {escape(status)}">{icon}{escape(badge)}</span></div>')


def chips(items: list[tuple[str, bool]]) -> str:
    return '<div class="mr-chips">' + "".join(
        f'<span class="{"accent" if accent else ""}">{escape(text)}</span>'
        for text, accent in items) + "</div>"


def details(info: dict) -> str:
    rows = "".join(f"<span>{escape(label)}: <b>{escape(value)}</b></span>"
                   for label, value in info.get("rows", []))
    links = "".join(
        f'<span class="{"accent" if link["accent"] else ""}">{escape(link["text"])}'
        + (f' · чому: {escape(link["why"])}' if link["why"] else "") + "</span>"
        for link in info.get("links", []))
    icon = icons.html(info["icon"], GOLD) if info.get("icon") else ""
    return (f'<div class="mr-node-head">{icon}{escape(info.get("head", ""))}</div>'
            f'<div class="mr-node-text">{escape(info.get("text", ""))}</div>'
            f'<div class="mr-rows">{rows}{links}</div>')


def journal(entries: list[dict]) -> str:
    return '<div class="mr-journal">' + "".join(
        f'<div class="mr-entry{" accent" if entry["accent"] else ""}">'
        f'<div><span>{escape(entry["what"])}</span><span>{escape(entry["who"])}</span></div>'
        + (f'<p>{escape(entry["why"])}</p>' if entry["why"] else "") + "</div>"
        for entry in entries) + "</div>"


def scale(marks: list[tuple[float, str]], step: int) -> str:
    """The journal's events under the Replay slider: one mark per event, coloured by who
    made it; events after the step are dark."""
    items = "".join(
        f'<div class="mark {escape(actor)}{" later" if index >= step else ""}" '
        f'style="left:{position * 100:.2f}%" title="{index + 1}"></div>'
        for index, (position, actor) in enumerate(marks))
    return f'<div class="mr-scale" aria-hidden="true">{items}</div>'



def tiles(totals: dict) -> str:
    knowledge = totals["knowledge"]
    items = (
        ("gold", totals["cases"], UK.plural("memory.tile_incidents", totals["cases"])
                                  + f"<br>{totals['resolved']} розв'язано · "
                                  f"{totals['open']} відкрито"),
        ("accent", totals["supported"], icons.html("check", LIGHT) + "гіпотези<br>підтверджено"),
        ("", totals["refuted"], icons.html("cross", SAGE) + "гіпотези<br>спростовано"),
        ("", knowledge, "знання<br>" + ("з'являться в M6" if not knowledge else "у пам'яті")),
    )
    return '<div class="mr-tiles">' + "".join(
        f'<div class="mr-tile {kind}"><b>{value}</b><span>{caption}</span></div>'
        for kind, value, caption in items) + "</div>"
