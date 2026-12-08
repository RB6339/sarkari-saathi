"""Tests for the Gradio page. Skipped when gradio is not installed."""

import pytest

gr = pytest.importorskip("gradio")

from app.web import build_ui  # noqa: E402
from tests.test_ui import FakeClient  # noqa: E402


def test_ui_builds():
    assert build_ui(FakeClient) is not None


def test_chatbot_uses_role_content_messages():
    """Gradio 5 defaults to an old 'tuples' format, which breaks our role/content messages."""
    demo = build_ui(FakeClient)
    chatbots = [b for b in demo.blocks.values() if isinstance(b, gr.Chatbot)]
    assert chatbots and getattr(chatbots[0], "type", "messages") == "messages"
