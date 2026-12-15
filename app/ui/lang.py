"""The language of the interface in this browser session.

Package 5 adds the UK / EN switch and keeps the choice between starts; until then every
session is Ukrainian.
"""

import streamlit as st

from app import i18n

STATE_KEY = "juli_lang"


def current() -> i18n.Translator:
    lang = st.session_state.get(STATE_KEY, i18n.DEFAULT)
    return i18n.translator(lang if lang in i18n.LANGUAGES else i18n.DEFAULT)
