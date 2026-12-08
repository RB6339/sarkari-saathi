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
NO_MIC = "Voice input needs Streamlit 1.40 or newer (pip install -U streamlit). Typing works."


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
    # A new mic_round gives the mic a fresh, empty widget. Without it the old
    # recording stays in the widget and gets sent again into the new chat.
    st.session_state.update(session=session, history=history, lang_label=label, last_audio=None,
                            recordings={}, mic_round=st.session_state.get("mic_round", 0) + 1)


def main() -> None:
    st.set_page_config(page_title="Sarkari Saathi", page_icon="🇮🇳")
    load_secret_key()

    st.title("Sarkari Saathi")
    st.caption("सरकारी योजना शोधा · सरकारी योजनाएँ खोजें · Find government schemes you can get")

    top_left, top_right = st.columns([3, 1], vertical_alignment="bottom")
    with top_left:
        label = st.radio("भाषा / Language", list(LANGUAGES), horizontal=True, key="lang_choice")
    if st.session_state.get("lang_label") != label:
        reset(label)
    lang = LANGUAGES[label]
    with top_right:
        if st.button(START_AGAIN[lang], use_container_width=True):
            reset(label)
            st.rerun()

    session = st.session_state.session
    history = st.session_state.history

    # Layout: chat first, then the mic right under the latest question, then the
    # text box (pinned to the bottom by Streamlit). The chat box is filled at the end,
    # after the user's new input has been handled.
    chat_box = st.container()

    # Voice: process each new recording once (Streamlit reruns the script on every click).
    # Older Streamlit versions have no audio_input; then the page still works with typing.
    audio = None
    if hasattr(st, "audio_input"):
        audio = st.audio_input(SPEAK[lang], key=f"mic_{st.session_state.mic_round}")
    else:
        st.info(NO_MIC)
    if audio is not None:
        data = audio.getvalue()
        # Each new recording gets its own file_id. (Comparing the bytes is not enough:
        # two recordings from a blocked mic are both pure silence and look identical.)
        recording_id = getattr(audio, "file_id", None) or hashlib.sha1(data).hexdigest()
        if recording_id != st.session_state.last_audio:
            st.session_state.last_audio = recording_id
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
                f.write(data)
                path = f.name
            if os.getenv("SAATHI_DEBUG_AUDIO"):   # keep a copy to check the microphone
                os.makedirs("debug_audio", exist_ok=True)
                with open(os.path.join("debug_audio", "last_recording.wav"), "wb") as f:
                    f.write(data)
            before = len(history)
            try:
                _, history, session = send_voice(path, history, session)
            finally:
                os.unlink(path)
            if len(history) > before:   # keep the recording so the user can play it back
                st.session_state.recordings[before] = data

    text = st.chat_input(TYPE_HERE[lang])
    if text:
        _, history, session = send(text, history, session)

    st.session_state.session = session
    st.session_state.history = history

    with chat_box:
        for i, msg in enumerate(history):
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])
                if i in st.session_state.recordings:
                    st.audio(st.session_state.recordings[i], format="audio/wav")

    st.caption("This is not an official government service. Always confirm on the official scheme website.")


main()
