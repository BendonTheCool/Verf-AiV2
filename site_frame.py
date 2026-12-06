"""Streamlit page that shows the Verif-AI website (served at ./site/) full-screen."""
import os

import streamlit as st

st.set_page_config(page_title="Verif-AI", page_icon=":material/policy:", layout="wide", initial_sidebar_state="collapsed")

hosted = os.environ.get("VERIFAI_HOSTED") == "1"
notice_height = 30 if hosted else 0

# Hide Streamlit's own chrome and pin the site iframe to the whole window.
st.html(f"""
<style>
  header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"],
  [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], footer {{ display: none !important; }}
  [data-testid="stAppViewContainer"], [data-testid="stMain"], .stMainBlockContainer, .block-container {{
    padding: 0 !important; margin: 0 !important; max-width: none !important; overflow: hidden !important;
  }}
  [data-testid="stIFrame"], iframe[title="st.iframe"], [data-testid="stElementContainer"] iframe {{
    position: fixed !important; left: 0; right: 0; bottom: 0; top: {notice_height}px;
    width: 100vw !important; height: calc(100vh - {notice_height}px) !important; border: 0 !important; z-index: 10;
  }}
  .verifai-notice {{
    position: fixed; top: 0; left: 0; right: 0; height: {notice_height}px; z-index: 11;
    display: flex; align-items: center; justify-content: center; padding: 0 12px;
    background: #1b2720; color: #e8efe9; font: 13px/1.2 system-ui, sans-serif; text-align: center;
  }}
</style>
""")

if hosted:
    st.html(
        '<div class="verifai-notice">Hosted version: files you check are uploaded to this server for analysis, '
        "not processed on your device. Temporary copies are deleted after analysis.</div>"
    )

# The srcdoc document moves the iframe to ./site/ relative to this page, which also
# works when the host serves the app under a path prefix (as Community Cloud does).
st.iframe(
    "<!DOCTYPE html><html><body><script>"
    "location.replace(new URL('site/', window.parent.location.href).href);"
    "</script></body></html>",
    height=600,
)
