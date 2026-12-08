"""Small wrapper around the Groq chat API.

Groq's API follows the OpenAI chat format, so this is just one POST request.
The key is read from the GROQ_API_KEY environment variable (put it in .env).
"""

from __future__ import annotations

import os
import re
import time

import httpx
from dotenv import load_dotenv

load_dotenv()

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_AUDIO_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
DEFAULT_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
# Each model has its own free-plan limit (8,000 tokens per minute), so when one is
# busy we try the next one instead of failing.
FALLBACK_MODELS = [m.strip() for m in os.getenv(
    "GROQ_FALLBACK_MODELS", "openai/gpt-oss-20b,qwen/qwen3.8-27b").split(",") if m.strip()]
MAX_WAIT_SECONDS = 8.0
# Whisper reports per segment how likely it is that there was no speech, and how sure
# it is of the words. Above / below these we treat the result as "didn't hear you".
MAX_NO_SPEECH_PROB = 0.6
MIN_AVG_LOGPROB = -1.0
SPEECH_MODEL = os.getenv("GROQ_SPEECH_MODEL", "whisper-large-v3")

# A short example sentence in the user's language. Whisper uses it as a hint for
# spelling and vocabulary, which helps a lot with Marathi words like "एकर" or "शेतकरी".
SPEECH_HINTS = {
    "mr": "नमस्कार. मी शेतकरी आहे. माझं वय 45 वर्षे आहे. मी सातारा, महाराष्ट्र येथे राहतो. "
          "माझ्याकडे 2 एकर जमीन आहे. माझं बँक खातं आहे. हो. नाही. माहित नाही.",
    "hi": "नमस्ते. मैं किसान हूँ. मेरी उम्र 45 साल है. मैं पुणे, महाराष्ट्र में रहता हूँ. "
          "मेरे पास 2 एकड़ ज़मीन है. मेरा बैंक खाता है. हाँ. नहीं. पता नहीं.",
}


class RateLimitError(RuntimeError):
    """Groq said "too many requests" for every model we tried."""


def _wait_seconds(resp: httpx.Response) -> float:
    """How long Groq asks us to wait, from the retry-after header or the error text."""
    header = resp.headers.get("retry-after")
    if header:
        try:
            return float(header)
        except ValueError:
            pass
    m = re.search(r"try again in ([\d.]+)s", resp.text)
    return float(m.group(1)) if m else 2.0


class GroqClient:
    def __init__(self, api_key: str | None = None, model: str = DEFAULT_MODEL, timeout: float = 30.0,
                 fallback_models: list[str] | None = None, sleep=time.sleep):
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY is not set. Add it to your .env file.")
        self.model = model
        self.timeout = timeout
        self.fallback_models = FALLBACK_MODELS if fallback_models is None else fallback_models
        self.sleep = sleep

    def chat(self, messages: list[dict], json_mode: bool = False, temperature: float = 0.0) -> str:
        """Send a chat request. On "too many requests" wait once if the wait is short,
        then try the fallback models. Raises RateLimitError if all of them are busy."""
        models = [self.model] + [m for m in self.fallback_models if m != self.model]
        last = None
        for model in models:
            for attempt in range(2):
                resp = self._post_chat(model, messages, json_mode, temperature)
                if resp.status_code == 429:
                    last = resp
                    wait = _wait_seconds(resp)
                    if attempt == 0 and wait <= MAX_WAIT_SECONDS:
                        self.sleep(wait + 0.5)
                        continue
                    break  # wait too long, or still busy: try the next model
                if resp.status_code != 200:
                    raise RuntimeError(f"Groq API error {resp.status_code} for model '{model}': {resp.text[:300]}")
                try:
                    return resp.json()["choices"][0]["message"]["content"] or ""
                except (ValueError, KeyError, IndexError, TypeError) as err:
                    raise RuntimeError(f"Unexpected reply from Groq: {resp.text[:300]}") from err
        raise RateLimitError(f"Groq is busy (rate limit) for all models: {last.text[:200] if last else ''}")

    def _post_chat(self, model, messages, json_mode, temperature) -> httpx.Response:
        payload = {"model": model, "messages": messages, "temperature": temperature,
                   "max_completion_tokens": 1024}
        if model.startswith("openai/gpt-oss"):
            payload["reasoning_effort"] = "low"   # far fewer hidden "thinking" tokens
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            return httpx.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
                timeout=self.timeout,
            )
        except httpx.HTTPError as err:
            raise RuntimeError(f"Could not reach Groq ({type(err).__name__}). Check your internet connection.") from err

    def transcribe(self, audio_path: str, language: str | None = None) -> str:
        """Speech to text with Whisper. language is "mr", "hi" or "en" (helps accuracy)."""
        data = {"model": SPEECH_MODEL, "response_format": "verbose_json", "temperature": "0"}
        if language:
            data["language"] = language
        if language in SPEECH_HINTS:
            data["prompt"] = SPEECH_HINTS[language]
        try:
            with open(audio_path, "rb") as f:
                resp = httpx.post(
                    GROQ_AUDIO_URL,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    data=data,
                    files={"file": (os.path.basename(audio_path), f)},
                    timeout=60.0,
                )
        except httpx.HTTPError as err:
            raise RuntimeError(f"Could not reach Groq ({type(err).__name__}). Check your internet connection.") from err

        if resp.status_code != 200:
            raise RuntimeError(f"Groq speech error {resp.status_code}: {resp.text[:300]}")
        try:
            body = resp.json()
        except ValueError as err:
            raise RuntimeError(f"Unexpected reply from Groq: {resp.text[:300]}") from err
        text = (body.get("text") or "").strip()
        if text and not _confident(body.get("segments") or []):
            return ""   # probably silence or noise that Whisper turned into made-up words
        return text


def _confident(segments: list[dict]) -> bool:
    """False when Whisper itself says it probably heard no speech, or is unsure of the words."""
    if not segments:
        return True
    if all(seg.get("no_speech_prob", 0) > MAX_NO_SPEECH_PROB for seg in segments):
        return False
    probs = [seg["avg_logprob"] for seg in segments if "avg_logprob" in seg]
    return not probs or sum(probs) / len(probs) >= MIN_AVG_LOGPROB
