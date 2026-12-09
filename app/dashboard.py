"""JULI in the browser and in the desktop window: the router of the pages.

Run from the repository root: ``python -m streamlit run app/dashboard.py``. The
standard page menu is hidden; ``app/ui/frame.py`` draws the JULI navigation.
"""

import streamlit as st

from app import streamlit_style as style
from app.ui import frame

st.set_page_config(page_title="JULI", page_icon=str(style.FAVICON), layout="wide",
                   initial_sidebar_state="expanded")

PAGES = {
    key: st.Page(page, title=title, url_path=url, default=(key == "home"))
    for key, title, page, url in frame.NAV_ITEMS if page is not None
}
current = st.navigation(list(PAGES.values()), position="hidden")
key = next(key for key, page in PAGES.items() if page == current)
frame.apply(key, live_logo=key != "home")  # home: the graph's refresh also sets the logo
style.apply()
current.run()
