"""Styles of the home page (v3): the left panel (chat, cases, a case) beside the graph.

Selectors on Streamlit internals of the home page are all here. Colours come from
``app.palette`` (contrast checked in the tests), fonts are the local ones of the app.
"""

from app import palette
from app.palette import rgba
from app.ui.frame import CONTENT_TOP

PANEL_MAX = 410                 # px
PANEL_SHARE = 32                # % of the width
CASE_PANEL_MAX = 560            # px: a case with its chat and proposal cards (M5b)
CASE_PANEL_SHARE = 40           # %
STACK_BELOW = 1080              # px of the window: the panel and the graph one under the other
TEXT, GOLD, BG = palette.TEXT, palette.GOLD, palette.BG
PANEL_BG = palette.SURFACE
MUTED = 0.72                    # secondary text in the panel (>= 4.5:1, tested)
BUBBLE_ALPHA = 0.08
USER_BUBBLE = palette.blend(TEXT, BUBBLE_ALPHA, PANEL_BG)  # the solid colour, for the contrast test
EVIDENCE_BAR = palette.SAGE

CSS = f"""<style>
[data-testid="stColumn"]:has(.st-key-home-panel) {{
  flex: 0 0 min({PANEL_SHARE}%, {PANEL_MAX}px) !important;
  width: min({PANEL_SHARE}%, {PANEL_MAX}px) !important; }}
[data-testid="stColumn"]:has(.home-wide) {{
  flex: 0 0 min({CASE_PANEL_SHARE}%, {CASE_PANEL_MAX}px) !important;
  width: min({CASE_PANEL_SHARE}%, {CASE_PANEL_MAX}px) !important; }}
.st-key-home-panel {{
  background: {PANEL_BG}; border: 1px solid {rgba(TEXT, 0.08)}; border-radius: 22px;
  padding: 16px 18px 14px; gap: 10px; overflow: hidden; flex-wrap: nowrap !important;
  height: calc(100vh - {CONTENT_TOP + 28}px) !important; min-height: 520px;
  flex: 0 0 auto !important; }}
.st-key-home-panel > div {{ flex: 0 0 auto; }}
.st-key-home-tabs {{ gap: 6px; background: {BG}; border-radius: 999px; padding: 4px;
  width: 100%; flex-wrap: nowrap; }}
.st-key-home-tabs [data-testid="stElementContainer"],
.st-key-home-tabs [data-testid="stButton"] {{ flex: 1 1 0; width: 100% !important; }}
.st-key-home-tabs button {{ width: 100%; border: none !important; border-radius: 999px !important;
  background: transparent !important; color: {rgba(TEXT, MUTED)} !important; min-height: 36px; }}
.st-key-home-tabs [class*="st-key-tab-active"] button {{ background: {palette.SURFACE2} !important;
  color: {TEXT} !important; font-weight: 500; }}
.st-key-home-tabs button strong {{ color: {GOLD}; font-weight: 600; margin-left: 4px; }}
.home-watch {{ font-size: 15.5px; color: {rgba(TEXT, MUTED)}; display: flex; gap: 8px;
  align-items: flex-start; line-height: 1.4; }}
.home-dot {{ width: 8px; height: 8px; border-radius: 50%; background: {GOLD}; flex: 0 0 auto;
  margin-top: 0.45em; }}
.home-dot.off {{ background: transparent; border: 1.5px solid {TEXT}; }}
.st-key-home-panel > div:has(.st-key-home-scroll),
.st-key-home-panel > .st-key-home-scroll {{ flex: 1 1 auto !important; min-height: 0;
  overflow-y: auto; }}
.st-key-home-scroll {{ padding-right: 4px; }}
.st-key-home-scroll.chat {{ justify-content: flex-end; }}
.home-note {{ font-size: 15.5px; color: {rgba(TEXT, MUTED)}; line-height: 1.45; }}
.st-key-home-hints button {{ width: 100%; text-align: left; justify-content: flex-start;
  background: transparent !important; border: 1px solid {rgba(TEXT, 0.14)} !important;
  border-radius: 14px !important; color: {TEXT} !important; font-size: 16px; }}
.st-key-home-hints button:hover {{ border-color: {GOLD} !important; }}
[data-testid="stChatMessageAvatarUser"], [data-testid="stChatMessageAvatarAssistant"] {{
  display: none; }}
[data-testid="stChatMessage"] {{ background: transparent; padding: 4px 0; font-size: 17px;
  line-height: 1.5; }}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {{
  background: {rgba(TEXT, BUBBLE_ALPHA)}; border-radius: 16px; padding: 10px 14px; margin-left: 40px;
  flex-direction: row-reverse; }}
.st-key-home-panel [data-testid="stChatInput"] {{ border-radius: 999px; background: {BG}; }}
.st-key-home-panel [data-testid="stChatInputSubmitButton"] {{
  background: {GOLD} !important; border-radius: 50% !important; width: 36px; height: 36px;
  color: {BG} !important; }}
.st-key-home-panel [data-testid="stChatInputSubmitButton"] svg {{ fill: {BG} !important;
  color: {BG} !important; }}
.st-key-home-panel [data-testid="stChatInputSubmitButton"]:disabled {{ opacity: .55; }}
.st-key-home-tools {{ gap: 12px; align-items: center; }}
.st-key-home-tools label, .st-key-home-tools button {{ font-size: 14.5px !important;
  color: {rgba(TEXT, MUTED)} !important; }}

/* cases */
[class*="st-key-case-"] button {{ width: 100%; text-align: left; justify-content: flex-start;
  background: {palette.SURFACE2} !important; border: 1px solid {rgba(TEXT, 0.1)} !important;
  border-radius: 14px !important; color: {TEXT} !important; padding: 10px 14px; }}
[class*="st-key-case-"] button > div {{ width: 100%; justify-content: flex-start; }}
[class*="st-key-case-testing-"] button {{ border: 1.5px solid {GOLD} !important;
  box-shadow: 0 0 14px {rgba(GOLD, 0.22)}; }}
[class*="st-key-home-row-"] {{ gap: 6px; }}
[class*="st-key-row-"] {{ gap: 6px !important; }}
[class*="st-key-row-"] button {{ border-radius: 999px !important; min-height: 34px;
  padding: 2px 10px; }}
[class*="st-key-row-"] button p {{ font-size: 14.5px; }}
[class*="st-key-home-row-"] {{ margin-bottom: 6px; }}
.st-key-home-panel [data-testid="stExpander"] summary p {{ font-size: 15.5px;
  color: {rgba(TEXT, MUTED)}; }}
.st-key-home-new button {{ width: 100%; background: transparent !important;
  border: 1px dashed {palette.SAGE} !important; border-radius: 14px !important;
  color: {TEXT} !important; }}
.st-key-home-back button {{ background: transparent !important; border: none !important;
  color: {GOLD} !important; padding-left: 0; }}
.home-case-title {{ font-family: Unbounded, sans-serif; font-size: 20.5px; font-weight: 600;
  line-height: 1.3; color: {TEXT}; }}
.home-badge {{ display: inline-block; font-size: 14px; padding: 2px 10px; border-radius: 999px;
  border: 1px solid {palette.SAGE}; color: {TEXT}; margin-top: 6px; }}
.home-timeline {{ list-style: none; margin: 0 !important; padding: 0 !important; display: flex; flex-direction: column;
  gap: 10px; }}
.home-timeline li {{ font-size: 16px; line-height: 1.45; color: {TEXT}; }}
.home-timeline .what {{ font-size: 13.5px; color: {rgba(TEXT, MUTED)}; display: block; }}
.home-timeline li.evidence {{ border-left: 3px solid {EVIDENCE_BAR}; padding-left: 10px; }}
.home-timeline li.hypothesis {{ color: {TEXT}; }}

/* a case: actions (T5) */
.st-key-home-actions {{ gap: 8px; }}
.st-key-home-actions button {{ border-radius: 999px !important; }}
.st-key-home-close-form, .st-key-home-reopen-form, .st-key-home-mistake-form {{ background: {palette.SURFACE2};
  border: 1px solid {rgba(TEXT, 0.1)}; border-radius: 14px; padding: 12px 14px; gap: 8px; }}
/* the case chat and proposal cards (M5b) */
.home-section {{ font-size: 13.5px; color: {rgba(TEXT, MUTED)}; text-transform: uppercase;
  letter-spacing: .06em; margin-top: 8px; border-top: 1px solid {palette.BORDER}; padding-top: 10px; }}
[class*="st-key-prop-"] {{ background: {palette.SURFACE2}; border: 1px solid {palette.BORDER};
  border-radius: 14px; padding: 10px 12px; gap: 6px; margin-left: 8px; }}
.home-prop-head {{ display: flex; justify-content: space-between; font-size: 13.5px;
  color: {rgba(TEXT, MUTED)}; text-transform: uppercase; letter-spacing: .05em; }}
.home-prop-state.pending {{ color: {GOLD}; }}
.home-prop-text {{ font-size: 16px; line-height: 1.45; color: {TEXT}; }}
.home-prop-original {{ font-size: 13.5px; line-height: 1.4; color: {rgba(TEXT, MUTED)}; }}
.home-prop-detail {{ font-size: 14.5px; line-height: 1.4; color: {rgba(TEXT, MUTED)}; }}
.home-prop-decision {{ font-size: 14.5px; color: {TEXT}; }}
.home-mark {{ display: inline-block; font-size: 14px; padding: 2px 10px; border-radius: 999px; }}
.home-mark.supported {{ background: {palette.HYPOTHESIS_STYLE["supported"][0]}; border: 1px solid {palette.HYPOTHESIS_STYLE["supported"][1]}; color: {palette.HYPOTHESIS_STYLE["supported"][2]}; }}
.home-mark.testing {{ background: {palette.HYPOTHESIS_STYLE["testing"][0]}; border: 1px solid {palette.HYPOTHESIS_STYLE["testing"][1]}; color: {palette.HYPOTHESIS_STYLE["testing"][2]}; }}
.home-mark.refuted {{ background: {palette.HYPOTHESIS_STYLE["refuted"][0]}; border: 1px solid {palette.HYPOTHESIS_STYLE["refuted"][1]}; color: {palette.HYPOTHESIS_STYLE["refuted"][2]}; }}
.home-flash {{ color: {TEXT}; border-left: 3px solid {GOLD}; padding-left: 10px; }}
/* half a screen and narrower: the panel on top at full width, the graph under it */
@media (max-width: {STACK_BELOW}px) {{
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-home-panel) {{
    flex-direction: column; }}
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-home-panel)
    > [data-testid="stColumn"] {{
    flex: 0 0 auto !important; width: 100% !important; min-width: 0; }}
  .st-key-home-panel {{ height: min(620px, calc(100vh - {CONTENT_TOP + 28}px)) !important;
    min-height: 460px; }}
}}
</style>"""
