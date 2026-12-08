"""Chat logic shared by the web pages (Streamlit and Gradio).

These are plain functions with no UI library imports, so they are easy to test.
A chat history is a list of {"role": "user" | "assistant", "content": str}.
"""

from __future__ import annotations

from app.chat.session import Session

LANGUAGES = {"मराठी": "mr", "हिंदी": "hi", "English": "en"}

NO_KEY = {
    "mr": "सर्व्हरवर GROQ_API_KEY सेट केलेली नाही.",
    "hi": "सर्वर पर GROQ_API_KEY सेट नहीं है।",
    "en": "GROQ_API_KEY is not set on the server.",
}
VOICE_EMPTY = {
    "mr": "आवाज ऐकू आला नाही. पुन्हा बोला किंवा टाइप करा.",
    "hi": "आवाज़ सुनाई नहीं दी। फिर से बोलिए या टाइप कीजिए।",
    "en": "I couldn't hear anything. Please speak again or type.",
}
START_AGAIN = {"mr": "पुन्हा सुरू करा", "hi": "फिर से शुरू करें", "en": "Start again"}


def _default_client():
    from app.llm.client import GroqClient
    return GroqClient()


def to_markdown(text: str) -> str:
    """Keep the line breaks of result cards when shown as markdown."""
    return text.replace("\n", "  \n")


def start(lang_label: str, make_client=_default_client):
    lang = LANGUAGES.get(lang_label, "mr")
    try:
        session = Session(make_client(), lang=lang)
    except RuntimeError:
        return None, [{"role": "assistant", "content": NO_KEY[lang]}]
    return session, [{"role": "assistant", "content": session.start().text}]


def send(text: str, history: list, session, shown: str | None = None):
    """shown is what appears in the user's bubble (for voice: the words we heard)."""
    text = (text or "").strip()
    if not text or session is None:
        return "", history, session
    history = history + [{"role": "user", "content": shown or text}]
    try:
        reply = session.handle(text)
        history.append({"role": "assistant", "content": to_markdown(reply.text)})
    except RuntimeError as err:
        history.append({"role": "assistant", "content": f"⚠️ {err}"})
    return "", history, session


def send_voice(audio_path: str | None, history: list, session):
    if not audio_path or session is None:
        return None, history, session
    try:
        text = session.client.transcribe(audio_path, language=session.lang)
    except RuntimeError as err:
        return None, history + [{"role": "assistant", "content": f"⚠️ {err}"}], session
    if not text:
        return None, history + [{"role": "assistant", "content": VOICE_EMPTY[session.lang]}], session
    _, history, session = send(text, history, session, shown=f"🎤 {text}")
    return None, history, session
