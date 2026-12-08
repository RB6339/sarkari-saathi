"""Quick checks on a voice recording before we send it to speech-to-text.

Whisper makes up words when the audio is silent or very short (for example the
same strange phrase every time). So we look at the recording first and tell the
user to speak again instead of showing invented text.
"""

from __future__ import annotations

import array
import math
import wave

MIN_SECONDS = 0.6
MIN_LOUDNESS = 300   # RMS of 16-bit samples; normal speech is usually well above 1000


def check_recording(path: str) -> str | None:
    """Return None if the recording looks usable, or "short" / "silent" / "quiet".
    "silent" means every sample is zero: the browser got no sound at all from the mic,
    which usually means the microphone is blocked in the browser or system settings.
    Files we can't read as 16-bit WAV (e.g. webm from the Gradio page) are let through."""
    try:
        with wave.open(path, "rb") as w:
            if w.getsampwidth() != 2:
                return None
            frames = w.readframes(w.getnframes())
            seconds = w.getnframes() / float(w.getframerate() or 1)
    except (wave.Error, EOFError, OSError):
        return None

    if seconds < MIN_SECONDS:
        return "short"
    samples = array.array("h", frames)
    if not samples:
        return "short"
    if not any(samples):
        return "silent"
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return "quiet" if rms < MIN_LOUDNESS else None


def loudness(path: str) -> dict:
    """Details for debugging a microphone: duration, sample rate, RMS and peak."""
    with wave.open(path, "rb") as w:
        rate, n, width, channels = w.getframerate(), w.getnframes(), w.getsampwidth(), w.getnchannels()
        frames = w.readframes(n)
    info = {"seconds": round(n / float(rate or 1), 2), "sample_rate": rate,
            "channels": channels, "sample_width": width}
    if width == 2:
        samples = array.array("h", frames)
        if samples:
            info["rms"] = round(math.sqrt(sum(s * s for s in samples) / len(samples)))
            info["peak"] = max(abs(s) for s in samples)
    return info
