"""Bugs found in the first real voice test on a Mac (December 2026)."""

import array
import json
import math
import wave

import httpx

from app.chat.answers import parse_short_answer
from app.chat.audio import check_recording, loudness
from app.chat.session import Session
from app.eligibility.engine import load_fields
from app.llm import client as client_module
from app.llm.client import GroqClient
from app.ui import VOICE_BUBBLE, VOICE_QUIET, VOICE_SILENT, send_voice, start

FIELDS = load_fields()


def make_wav(path, seconds=2.0, amplitude=6000, rate=16000):
    samples = array.array("h", (int(amplitude * math.sin(2 * math.pi * 220 * i / rate))
                                for i in range(int(seconds * rate))))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(samples.tobytes())
    return str(path)


class Fake:
    def __init__(self, extract=None, heard="हो"):
        self.extract = extract or {}
        self.heard = heard
        self.transcribed = 0

    def chat(self, messages, json_mode=False, temperature=0.0):
        return json.dumps(self.extract)

    def transcribe(self, path, language=None):
        self.transcribed += 1
        return self.heard


# ---------- BUG-4: silent / unclear audio must not become made-up words ----------

def test_silent_recording_is_caught_before_whisper(tmp_path):
    assert check_recording(make_wav(tmp_path / "silent.wav", amplitude=0)) == "silent"
    assert check_recording(make_wav(tmp_path / "quiet.wav", amplitude=100)) == "quiet"
    assert check_recording(make_wav(tmp_path / "short.wav", seconds=0.3)) == "short"
    assert check_recording(make_wav(tmp_path / "ok.wav")) is None
    assert check_recording(str(tmp_path / "missing.webm")) is None   # can't read: let it through
    assert loudness(make_wav(tmp_path / "ok2.wav"))["rms"] > 3000


def test_quiet_recording_shows_help_and_skips_whisper(tmp_path):
    client = Fake()
    session, history = start("मराठी", lambda: client)
    _, history, _ = send_voice(make_wav(tmp_path / "quiet.wav", amplitude=100), history, session)
    assert client.transcribed == 0
    assert history[-2] == {"role": "user", "content": VOICE_BUBBLE}   # bubble for the play button
    assert history[-1]["content"] == VOICE_QUIET["mr"]


def test_blocked_microphone_gets_permission_help(tmp_path):
    """Real case from the Mac test: 3.8 s recording, every sample 0 (mic blocked by the system)."""
    client = Fake()
    session, history = start("मराठी", lambda: client)
    _, history, _ = send_voice(make_wav(tmp_path / "zeros.wav", seconds=3.8, amplitude=0), history, session)
    assert client.transcribed == 0
    assert history[-1]["content"] == VOICE_SILENT["mr"]
    assert "Privacy & Security" in history[-1]["content"]


def _whisper_reply(monkeypatch, body):
    seen = {}

    def fake_post(url, **kwargs):
        seen.update(kwargs["data"])
        return httpx.Response(200, json=body)

    monkeypatch.setattr(client_module.httpx, "post", fake_post)
    return seen


def test_whisper_unsure_result_is_dropped(monkeypatch, tmp_path):
    seen = _whisper_reply(monkeypatch, {"text": "प्रश्नावा प्रश्नावा.",
                                        "segments": [{"avg_logprob": -1.6, "no_speech_prob": 0.2}]})
    assert GroqClient(api_key="x").transcribe(make_wav(tmp_path / "a.wav"), "mr") == ""
    assert seen["response_format"] == "verbose_json"


def test_whisper_no_speech_result_is_dropped(monkeypatch, tmp_path):
    _whisper_reply(monkeypatch, {"text": "प्रश्नावा प्रश्नावा.",
                                 "segments": [{"avg_logprob": -0.3, "no_speech_prob": 0.9}]})
    assert GroqClient(api_key="x").transcribe(make_wav(tmp_path / "a.wav"), "mr") == ""


def test_whisper_confident_result_is_kept(monkeypatch, tmp_path):
    _whisper_reply(monkeypatch, {"text": "मी शेतकरी आहे",
                                 "segments": [{"avg_logprob": -0.25, "no_speech_prob": 0.01}]})
    assert GroqClient(api_key="x").transcribe(make_wav(tmp_path / "a.wav"), "mr") == "मी शेतकरी आहे"


# ---------- BUG-5: never ask a man (or unknown gender) about pregnancy ----------

def asked_fields(session, first, answers, limit=40):
    reply = session.handle(first)
    asked = []
    while not reply.done and len(asked) < limit:
        asked.append(reply.asked_field)
        reply = session.handle(answers.get(reply.asked_field, "नाही"))
    return asked


def test_male_is_never_asked_about_pregnancy():
    s = Session(Fake({"age": 30, "state": "maharashtra"}), lang="mr")
    asked = asked_fields(s, "मी 30 वर्षांचा आहे", {"gender": "पुरुष"})
    assert "gender" in asked
    assert "is_pregnant_or_new_mother" not in asked


def test_unknown_gender_is_never_asked_about_pregnancy():
    s = Session(Fake({"age": 30, "state": "maharashtra"}), lang="mr")
    asked = asked_fields(s, "मी 30 वर्षांचा आहे", {"gender": "माहित नाही"})
    assert "is_pregnant_or_new_mother" not in asked


def test_woman_is_asked_about_pregnancy():
    s = Session(Fake({"age": 25, "state": "maharashtra"}), lang="mr")
    asked = asked_fields(s, "मी 25 वर्षांची आहे", {"gender": "महिला", "is_poor_household": "हो"})
    assert "is_pregnant_or_new_mother" in asked


# ---------- BUG-6: land size only for land owners, and "nahi" means 0 ----------

def test_no_land_questions_when_land_unknown_or_no():
    for land_answer in ["नाही", "माहित नाही"]:
        s = Session(Fake({"age": 30, "state": "maharashtra"}), lang="mr")
        asked = asked_fields(s, "मी 30 वर्षांचा आहे", {"owns_cultivable_land": land_answer, "gender": "पुरुष"})
        assert "land_hectares" not in asked
        assert "is_pm_kisan_beneficiary" not in asked


def test_land_nahi_means_zero():
    assert parse_short_answer("nahi", FIELDS["land_hectares"]) == 0


# ---------- BUG-7: stretched words ----------

def test_stretched_yes_and_no():
    for word in ["hoo", "hooo", "haaan", "Hooo!"]:
        assert parse_short_answer(word, FIELDS["has_bank_account"]) is True, word
    for word in ["nahii", "nooo", "naahi"]:
        assert parse_short_answer(word, FIELDS["has_bank_account"]) is False, word
    assert parse_short_answer("100", FIELDS["monthly_pension"]) == 100   # numbers are not squashed
