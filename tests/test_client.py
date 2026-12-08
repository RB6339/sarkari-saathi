import httpx
import pytest

from app.llm import client as client_module
from app.llm.client import GroqClient


def test_missing_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        GroqClient()


def test_api_error_shows_model_and_reason(monkeypatch):
    def fake_post(url, **kwargs):
        return httpx.Response(404, json={"error": {"message": "model not found"}})

    monkeypatch.setattr(client_module.httpx, "post", fake_post)
    c = GroqClient(api_key="test", model="old-model")
    with pytest.raises(RuntimeError, match="404.*old-model.*model not found"):
        c.chat([{"role": "user", "content": "hi"}])


def test_returns_message_text(monkeypatch):
    def fake_post(url, **kwargs):
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})

    monkeypatch.setattr(client_module.httpx, "post", fake_post)
    assert GroqClient(api_key="test").chat([{"role": "user", "content": "hi"}]) == "hello"


def test_transcribe_sends_language_and_returns_text(monkeypatch, tmp_path):
    seen = {}

    def fake_post(url, **kwargs):
        seen["url"] = url
        seen["data"] = kwargs["data"]
        return httpx.Response(200, json={"text": "  मी शेतकरी आहे  "})

    audio = tmp_path / "voice.webm"
    audio.write_bytes(b"fake audio")
    monkeypatch.setattr(client_module.httpx, "post", fake_post)
    text = GroqClient(api_key="test").transcribe(str(audio), language="mr")
    assert text == "मी शेतकरी आहे"
    assert seen["url"].endswith("/audio/transcriptions")
    assert seen["data"]["language"] == "mr"
    assert "शेतकरी" in seen["data"]["prompt"]     # Marathi spelling hint is sent


def test_transcribe_error(monkeypatch, tmp_path):
    audio = tmp_path / "voice.webm"
    audio.write_bytes(b"x")
    monkeypatch.setattr(client_module.httpx, "post", lambda *a, **k: httpx.Response(400, text="bad audio"))
    with pytest.raises(RuntimeError, match="speech error 400"):
        GroqClient(api_key="test").transcribe(str(audio))


def _chat_ok(text="ok"):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def _busy(wait="3.5"):
    return httpx.Response(429, headers={"retry-after": wait}, text="Rate limit reached. Please try again in 3.5s.")


def test_rate_limit_waits_then_retries_same_model(monkeypatch):
    replies = [_busy(), _chat_ok("hello")]
    sent, slept = [], []

    def fake_post(url, **kwargs):
        sent.append(kwargs["json"]["model"])
        return replies.pop(0)

    monkeypatch.setattr(client_module.httpx, "post", fake_post)
    c = GroqClient(api_key="x", model="m1", fallback_models=["m2"], sleep=slept.append)
    assert c.chat([]) == "hello"
    assert sent == ["m1", "m1"] and slept == [4.0]


def test_rate_limit_falls_back_to_next_model(monkeypatch):
    replies = [_busy(), _busy(), _chat_ok("from m2")]
    sent = []

    def fake_post(url, **kwargs):
        sent.append(kwargs["json"]["model"])
        return replies.pop(0)

    monkeypatch.setattr(client_module.httpx, "post", fake_post)
    c = GroqClient(api_key="x", model="m1", fallback_models=["m2"], sleep=lambda s: None)
    assert c.chat([]) == "from m2"
    assert sent == ["m1", "m1", "m2"]


def test_long_wait_skips_straight_to_next_model(monkeypatch):
    replies = [_busy(wait="40"), _chat_ok("from m2")]
    sent = []

    def fake_post(url, **kwargs):
        sent.append(kwargs["json"]["model"])
        return replies.pop(0)

    monkeypatch.setattr(client_module.httpx, "post", fake_post)
    c = GroqClient(api_key="x", model="m1", fallback_models=["m2"], sleep=lambda s: None)
    assert c.chat([]) == "from m2"
    assert sent == ["m1", "m2"]


def test_all_models_busy_raises_rate_limit_error(monkeypatch):
    monkeypatch.setattr(client_module.httpx, "post", lambda *a, **k: _busy())
    c = GroqClient(api_key="x", model="m1", fallback_models=["m2"], sleep=lambda s: None)
    with pytest.raises(client_module.RateLimitError):
        c.chat([])


def test_gpt_oss_uses_low_reasoning_to_save_tokens(monkeypatch):
    seen = {}

    def fake_post(url, **kwargs):
        seen.update(kwargs["json"])
        return _chat_ok()

    monkeypatch.setattr(client_module.httpx, "post", fake_post)
    GroqClient(api_key="x", model="openai/gpt-oss-120b", fallback_models=[]).chat([])
    assert seen["reasoning_effort"] == "low"
    assert seen["max_completion_tokens"] == 1024
