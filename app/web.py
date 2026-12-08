"""Gradio version of the web page (for running locally).

    pip install gradio
    python web.py

The chat logic lives in app/ui.py and is shared with the Streamlit page.
"""

from __future__ import annotations

import inspect

import gradio as gr

from app.ui import LANGUAGES, START_AGAIN, _default_client, send, send_voice, start


def chatbot_kwargs() -> dict:
    """Gradio 5 needs type="messages" for role/content messages; Gradio 6 removed the option."""
    if "type" in inspect.signature(gr.Chatbot.__init__).parameters:
        return {"type": "messages"}
    return {}


def build_ui(make_client=_default_client) -> gr.Blocks:
    with gr.Blocks(title="Sarkari Saathi") as demo:
        gr.Markdown(
            "# Sarkari Saathi\n"
            "सरकारी योजना शोधा · सरकारी योजनाएँ खोजें · Find government schemes you can get"
        )
        lang = gr.Radio(list(LANGUAGES), value="मराठी", label="भाषा / Language")
        chat = gr.Chatbot(height=480, label="Saathi", **chatbot_kwargs())
        with gr.Row():
            box = gr.Textbox(placeholder="इथे लिहा... / यहाँ लिखें... / Type here...",
                             show_label=False, scale=5)
            send_btn = gr.Button("➤", scale=1, variant="primary")
        mic = gr.Audio(sources=["microphone"], type="filepath", label="🎤 बोला / बोलिए / Speak")
        restart = gr.Button(START_AGAIN["mr"])
        gr.Markdown(
            "<small>This is not an official government service. "
            "Always confirm on the official scheme website.</small>"
        )

        state = gr.State()

        def _start(label):
            session, history = start(label, make_client)
            return session, history, gr.update(value=START_AGAIN[LANGUAGES[label]])

        demo.load(_start, lang, [state, chat, restart])
        lang.change(_start, lang, [state, chat, restart])
        restart.click(_start, lang, [state, chat, restart])
        box.submit(send, [box, chat, state], [box, chat, state])
        send_btn.click(send, [box, chat, state], [box, chat, state])
        mic.stop_recording(send_voice, [mic, chat, state], [mic, chat, state])

    return demo
