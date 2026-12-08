"""Sarkari Saathi web page (Streamlit). This is the version that runs online.

    streamlit run streamlit_app.py

The Groq key comes from .env locally, or from the app's Secrets on Streamlit Cloud.
"""

from __future__ import annotations

import hashlib
import os
import tempfile

import streamlit as st

from app.ui import LANGUAGES, START_AGAIN, _default_client, send, send_voice, start

TYPE_HERE = {"mr": "इथे लिहा...", "hi": "यहाँ लिखें...", "en": "Type here..."}
SPEAK = {"mr": "🎤 बोला", "hi": "🎤 बोलिए", "en": "🎤 Speak"}


def load_secret_key() -> None:
    """On Streamlit Cloud the key is in st.secrets; copy it to the environment for the client."""
    if os.getenv("GROQ_API_KEY"):
        return
    try:
        key = st.secrets.get("GROQ_API_KEY")
    except Exception:  # no secrets file locally
        key = None
    if key:
        os.environ["GROQ_API_KEY"] = key


def reset(label: str) -> None:
    session, history = start(label, _default_client)
    st.session_state.update(session=session, history=history, lang_label=label, last_audio=None)


def main() -> None:
    st.set_page_config(page_title="Sarkari Saathi", page_icon="🇮🇳")
    load_secret_key()

    st.title("Sarkari Saathi")
    st.caption("सरकारी योजना शोधा · सरकारी योजनाएँ खोजें · Find government schemes you can get")

    label = st.radio("भाषा / Language", list(LANGUAGES), horizontal=True, key="lang_choice")
    if st.session_state.get("lang_label") != label:
        reset(label)
    lang = LANGUAGES[label]

    session = st.session_state.session
    history = st.session_state.history

    # Voice: process each new recording once (Streamlit reruns the script on every click).
    audio = st.audio_input(SPEAK[lang])
    if audio is not None:
        data = audio.getvalue()
        digest = hashlib.sha1(data).hexdigest()
        if digest != st.session_state.last_audio:
            st.session_state.last_audio = digest
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(data)
                path = f.name
            try:
                _, history, session = send_voice(path, history, session)
            finally:
                os.unlink(path)

    text = st.chat_input(TYPE_HERE[lang])
    if text:
        _, history, session = send(text, history, session)

    st.session_state.session = session
    st.session_state.history = history

    for msg in history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    if st.button(START_AGAIN[lang]):
        reset(label)
        st.rerun()

    st.caption("This is not an official government service. Always confirm on the official scheme website.")


main()
