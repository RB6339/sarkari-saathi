"""Chat logic shared by the web pages (Streamlit and Gradio).

These are plain functions with no UI library imports, so they are easy to test.
A chat history is a list of {"role": "user" | "assistant", "content": str}.
"""

from __future__ import annotations

from app.chat.audio import check_recording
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
VOICE_QUIET = {
    "mr": "आवाज नीट ऐकू आला नाही. माईक जवळ धरून थोडं मोठ्याने आणि 2-3 सेकंद बोला, किंवा टाइप करा.",
    "hi": "आवाज़ ठीक से सुनाई नहीं दी। माइक पास रखकर थोड़ा ज़ोर से 2-3 सेकंड बोलिए, या टाइप कीजिए।",
    "en": "I couldn't hear that clearly. Hold the mic closer and speak a bit louder for 2-3 seconds, or type.",
}
VOICE_SILENT = {
    "mr": "मायक्रोफोनमधून काहीच आवाज आला नाही. ब्राउझरला माईक वापरण्याची परवानगी आहे का ते तपासा "
          "(Mac: System Settings → Privacy & Security → Microphone). तोपर्यंत टाइप करा.",
    "hi": "माइक्रोफ़ोन से कोई आवाज़ नहीं आई। ब्राउज़र को माइक की अनुमति है या नहीं, जाँचें "
          "(Mac: System Settings → Privacy & Security → Microphone)। तब तक टाइप कीजिए।",
    "en": "Your microphone sent no sound at all. Check that the browser is allowed to use the mic "
          "(Mac: System Settings → Privacy & Security → Microphone). You can type meanwhile.",
}
VOICE_BUBBLE = "🎤 …"   # shown in the user's bubble when we could not get any words
START_AGAIN = {"mr": "पुन्हा सुरू करा", "hi": "फिर से शुरू करें", "en": "Start again"}
BUSY = {
    "mr": "सध्या खूप लोक वापरत आहेत. कृपया एक मिनिटाने पुन्हा पाठवा. (हो / नाही / आकडे असलेली छोटी उत्तरे लगेच चालतात.)",
    "hi": "अभी बहुत लोग इस्तेमाल कर रहे हैं। कृपया एक मिनट बाद फिर भेजें। (हाँ / नहीं / संख्या वाले छोटे जवाब तुरंत चलते हैं।)",
    "en": "Lots of people are using this right now. Please send that again in a minute. "
          "(Short answers like yes / no / a number still work right away.)",
}


def _error_text(err: Exception, lang: str) -> str:
    from app.llm.client import RateLimitError
    if isinstance(err, RateLimitError):
        return BUSY[lang]
    return f"⚠️ {err}"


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
        history.append({"role": "assistant", "content": _error_text(err, session.lang)})
    return "", history, session


def send_voice(audio_path: str | None, history: list, session):
    if not audio_path or session is None:
        return None, history, session
    # Every recording gets a user bubble (the page can attach a play button to it),
    # followed by either the normal reply or a short explanation of what went wrong.
    mine = {"role": "user", "content": VOICE_BUBBLE}
    problem = check_recording(audio_path)
    if problem:   # silent, too quiet or too short: don't let Whisper guess
        text = VOICE_SILENT if problem == "silent" else VOICE_QUIET
        return None, history + [mine, {"role": "assistant", "content": text[session.lang]}], session
    try:
        text = session.client.transcribe(audio_path, language=session.lang)
    except RuntimeError as err:
        return None, history + [mine, {"role": "assistant", "content": _error_text(err, session.lang)}], session
    if not text:
        return None, history + [mine, {"role": "assistant", "content": VOICE_EMPTY[session.lang]}], session
    _, history, session = send(text, history, session, shown=f"🎤 {text}")
    return None, history, session
