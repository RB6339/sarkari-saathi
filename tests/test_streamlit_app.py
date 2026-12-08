"""Runs the real Streamlit page in Streamlit's test runner, with a fake LLM."""

import json

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

import app.ui as ui  # noqa: E402


class FakeClient:
    def chat(self, messages, json_mode=False, temperature=0.0):
        return json.dumps({"age": 45, "state": "maharashtra", "owns_cultivable_land": True,
                           "is_cultivator": True, "land_acres": 2})

    def transcribe(self, path, language=None):
        return "45"


@pytest.fixture
def page(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr(ui, "_default_client", lambda: FakeClient())
    at = AppTest.from_file("../streamlit_app.py", default_timeout=10)
    at.run()
    return at


def bot_texts(at):
    return [m.markdown[0].value for m in at.chat_message if m.name == "assistant"]


def test_page_starts_in_marathi(page):
    assert "नमस्कार" in bot_texts(page)[0]
    assert not page.exception


def test_typing_a_message_moves_the_chat_on(page):
    page.chat_input[0].set_value("मी साताऱ्याचा 45 वर्षांचा शेतकरी आहे, 2 एकर जमीन आहे").run()
    texts = bot_texts(page)
    assert len(texts) == 2
    assert "पुरुष" in texts[-1] or "?" in texts[-1]
    assert not page.exception


def test_switching_language_restarts_in_english(page):
    page.radio(key="lang_choice").set_value("English").run()
    assert bot_texts(page) == [bot_texts(page)[0]]
    assert "Hello" in bot_texts(page)[0]


def test_start_again_clears_chat(page):
    page.chat_input[0].set_value("I am 45").run()
    page.button[0].click().run()
    assert len(bot_texts(page)) == 1


def test_start_again_gives_a_fresh_mic(page):
    """The old recording used to stay in the mic and get sent again after 'Start again'."""
    before = page.session_state["mic_round"]
    page.button[0].click().run()
    assert page.session_state["mic_round"] == before + 1
    assert page.session_state["last_audio"] is None


def test_language_switch_gives_a_fresh_mic(page):
    before = page.session_state["mic_round"]
    page.radio(key="lang_choice").set_value("हिंदी").run()
    assert page.session_state["mic_round"] == before + 1


def test_page_works_on_old_streamlit_without_mic(monkeypatch):
    """Streamlit before 1.40 has no audio_input; the page must still work with typing."""
    import streamlit as st

    monkeypatch.setenv("GROQ_API_KEY", "test")
    monkeypatch.setattr(ui, "_default_client", lambda: FakeClient())
    monkeypatch.delattr(st, "audio_input", raising=False)   # already missing on old versions
    at = AppTest.from_file("../streamlit_app.py", default_timeout=10)
    at.run()
    assert not at.exception
    assert "Streamlit 1.40" in at.info[0].value
    at.chat_input[0].set_value("I am 45").run()
    assert len(bot_texts(at)) == 2
