import gradio as gr
from brain import generate_chat_reply, get_local_models, route_message


def respond(user_message, history, selected_model, current_image):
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
            return history, "", current_image

        reply = generate_chat_reply(history[:-1], user_message, selected_model)
        history.append({"role": "assistant", "content": reply})
        return history, "", current_image

    except Exception as exc:
        error_msg = (
            f"Apologies, sir—I couldn't reach Ollama ({exc}). "
            "Please ensure Ollama is running locally and your selected model is installed."
        )
        history.append({"role": "assistant", "content": error_msg})
        return history, "", current_image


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

        with gr.Row():
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(height=440, label="Conversation")
                msg_box = gr.Textbox(
                    placeholder="Type a message to Aether...",
                    label="Your Input",
                    autofocus=True,
                )
                with gr.Row():
                    send_btn = gr.Button("Send", variant="primary")
                    clear_btn = gr.Button("Clear Chat")

            with gr.Column(scale=2):
                image_panel = gr.Image(
                    label="Generated Visuals (Phase 4 VAE-GAN)",
                    type="filepath",
                    height=320,
                )

        refresh_btn.click(fn=refresh_models, outputs=[model_dropdown])

        send_btn.click(
            fn=respond,
            inputs=[msg_box, chatbot, model_dropdown, image_panel],
            outputs=[chatbot, msg_box, image_panel],
        )
        msg_box.submit(
            fn=respond,
            inputs=[msg_box, chatbot, model_dropdown, image_panel],
            outputs=[chatbot, msg_box, image_panel],
        )
        clear_btn.click(fn=lambda: ([], "", None), outputs=[chatbot, msg_box, image_panel])

    return demo


if __name__ == "__main__":
    app = build_ui()
    app.launch()

