"""Streamlit entry point for Verif-AI.

`streamlit run streamlit_app.py` serves the original Verif-AI website, unchanged,
under /site/ (the same FastAPI app as server.py), and a Streamlit page at / that
shows that site full-screen. This is the file to select on Streamlit Community Cloud.

Locally, use start-streamlit.ps1, which binds to 127.0.0.1 only.
"""
from __future__ import annotations

import os
import sys
import threading
from contextlib import asynccontextmanager

import streamlit as st
from starlette.routing import Mount


def _bound_to_loopback() -> bool:
    try:
        address = st.get_option("server.address")
    except Exception:  # noqa: BLE001 - config not loaded; treat as hosted
        address = None
    return address in {"127.0.0.1", "localhost", "::1"}


# Decide this before server.py is imported: it relaxes the localhost-only check
# for a public host while still refusing cross-site uploads.
if not _bound_to_loopback():
    os.environ["VERIFAI_HOSTED"] = "1"

import server  # noqa: E402 - must follow the hosted-mode decision


def _prefetch_models():
    try:
        from model_setup import ensure_models

        ensure_models()
    except Exception as exc:  # noqa: BLE001 - retried before the first analysis
        print(f"Model prefetch failed: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)


@asynccontextmanager
async def _lifespan(_app):
    # Start fetching the face-model weights at boot so the first analysis is quicker.
    threading.Thread(target=_prefetch_models, name="verifai-model-prefetch", daemon=True).start()
    yield


app = st.App("site_frame.py", routes=[Mount("/site", app=server.app)], lifespan=_lifespan)
