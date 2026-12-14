import gradio as gr
from brain import generate_chat_reply, get_local_models, route_message
from voice import record_audio, speak_text, transcribe_audio
from wake_word import listen_for_wake_word


def _process_turn(
    user_message: str,
    history: list[dict],
    selected_model: str,
    current_image: str | None,
    speak_reply: bool,
):
    if not user_message or not user_message.strip():
        return history, "", current_image

    history = list(history or [])
    history.append({"role": "user", "content": user_message})

    try:
        decision = route_message(user_message, selected_model)

        if decision.mode == "image":
            reply = (
                f"Understood, sir. Image request detected for: '{decision.image_prompt or user_message}'. "
                "My custom VAE-GAN generator (image_maker.py) will be wired in during Phase 4."
            )
            history.append({"role": "assistant", "content": reply})
            if speak_reply:
                speak_text(reply)
            return history, "", current_image

        reply = generate_chat_reply(history[:-1], user_message, selected_model)
        history.append({"role": "assistant", "content": reply})
        if speak_reply:
            speak_text(reply)
        return history, "", current_image

    except Exception as exc:
        error_msg = (
            f"Apologies, sir—I couldn't reach Ollama ({exc}). "
            "Please ensure Ollama is running locally and your selected model is installed."
        )
        history.append({"role": "assistant", "content": error_msg})
        return history, "", current_image


def respond(
    user_message: str,
    history: list[dict],
    selected_model: str,
    current_image: str | None,
    speak_reply: bool,
):
    return _process_turn(user_message, history, selected_model, current_image, speak_reply)


def voice_turn(
    duration_sec: float,
    history: list[dict],
    selected_model: str,
    current_image: str | None,
    speak_reply: bool,
):
    history = list(history or [])
    try:
        audio_path = record_audio(duration_sec=float(duration_sec))
        transcript = transcribe_audio(audio_path)
        if not transcript:
            history.append(
                {
                    "role": "assistant",
                    "content": "I didn't catch any speech, sir. Please try speaking again.",
                }
            )
            return history, current_image, "No speech detected."

        updated_history, _, updated_image = _process_turn(
            transcript, history, selected_model, current_image, speak_reply
        )
        return updated_history, updated_image, f"Heard: \"{transcript}\""
    except Exception as exc:
        history.append({"role": "assistant", "content": f"Voice error, sir: {exc}"})
        return history, current_image, f"Error: {exc}"


def wake_and_talk(
    threshold: float,
    duration_sec: float,
    history: list[dict],
    selected_model: str,
    current_image: str | None,
    speak_reply: bool,
):
    history = list(history or [])
    try:
        detected = listen_for_wake_word(threshold=float(threshold), timeout_sec=30.0)
        if not detected:
            return history, current_image, "Wake-word timeout (30s) — no trigger detected."

        audio_path = record_audio(duration_sec=float(duration_sec))
        transcript = transcribe_audio(audio_path)
        if not transcript:
            return history, current_image, f"Wake word '{detected}' triggered, but no speech heard."

        updated_history, _, updated_image = _process_turn(
            transcript, history, selected_model, current_image, speak_reply
        )
        return updated_history, updated_image, f"Wake '{detected}' -> \"{transcript}\""
    except Exception as exc:
        return history, current_image, f"Wake-word error: {exc}"


def refresh_models():
    models = get_local_models()
    return gr.Dropdown(choices=models, value=models[0])


def build_ui():
    available_models = get_local_models()
    default_model = available_models[0]

    with gr.Blocks(title="Aether — Local AI Assistant") as demo:
        gr.Markdown("# Aether\nLocal-first personal AI assistant powered by Ollama.")

        with gr.Row():
            model_dropdown = gr.Dropdown(
                label="Local Ollama Model",
                choices=available_models,
                value=default_model,
                scale=4,
            )
            refresh_btn = gr.Button("Refresh Models", scale=1)
            speak_toggle = gr.Checkbox(label="Speak Replies (TTS)", value=True, scale=1)

        with gr.Row():
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(height=420, label="Conversation")
                msg_box = gr.Textbox(
                    placeholder="Type a message to Aether...",
                    label="Your Input",
                    autofocus=True,
                )
                with gr.Row():
                    send_btn = gr.Button("Send", variant="primary")
                    clear_btn = gr.Button("Clear Chat")

                with gr.Row():
                    listen_dur = gr.Slider(
                        minimum=2.0,
                        maximum=10.0,
                        step=0.5,
                        value=5.0,
                        label="Record Seconds",
                    )
                    wake_thresh = gr.Slider(
                        minimum=0.2,
                        maximum=0.9,
                        step=0.05,
                        value=0.5,
                        label="Wake Threshold",
                    )

                with gr.Row():
                    talk_btn = gr.Button("Record & Ask")
                    wake_btn = gr.Button("Listen for Wake Word (30s)")

                voice_status = gr.Textbox(
                    label="Voice / Wake Status",
                    value="Ready.",
                    interactive=False,
                )

            with gr.Column(scale=2):
                image_panel = gr.Image(
                    label="Generated Visuals (Phase 4 VAE-GAN)",
                    type="filepath",
                    height=320,
                )

        refresh_btn.click(fn=refresh_models, outputs=[model_dropdown])

        send_btn.click(
            fn=respond,
            inputs=[msg_box, chatbot, model_dropdown, image_panel, speak_toggle],
            outputs=[chatbot, msg_box, image_panel],
        )
        msg_box.submit(
            fn=respond,
            inputs=[msg_box, chatbot, model_dropdown, image_panel, speak_toggle],
            outputs=[chatbot, msg_box, image_panel],
        )
        talk_btn.click(
            fn=voice_turn,
            inputs=[listen_dur, chatbot, model_dropdown, image_panel, speak_toggle],
            outputs=[chatbot, image_panel, voice_status],
        )
        wake_btn.click(
            fn=wake_and_talk,
            inputs=[wake_thresh, listen_dur, chatbot, model_dropdown, image_panel, speak_toggle],
            outputs=[chatbot, image_panel, voice_status],
        )
        clear_btn.click(
            fn=lambda: ([], "", None, "Ready."),
            outputs=[chatbot, msg_box, image_panel, voice_status],
        )

    return demo


if __name__ == "__main__":
    app = build_ui()
    app.launch()
