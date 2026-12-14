from typing import Literal
import ollama
from pydantic import BaseModel, Field


AETHER_SYSTEM_PROMPT = (
    "You are Aether, a sharp, loyal, and polite personal AI assistant. "
    "Respond clearly, concisely, and helpfully without unnecessary fluff."
)


class RouteDecision(BaseModel):
    mode: Literal["chat", "image"] = Field(
        description="Use 'image' if the user asks to draw, generate, paint, or create a picture/image; otherwise 'chat'."
    )
    image_prompt: str = Field(
        default="",
        description="If mode is 'image', a concise visual prompt describing the requested image."
    )


def get_local_models() -> list[str]:
    """Return model names available in the local Ollama instance."""
    try:
        response = ollama.list()
        models = getattr(response, "models", None) or response.get("models", [])
        names: list[str] = []
        for m in models:
            name = getattr(m, "model", None) or getattr(m, "name", None) or (m.get("model") or m.get("name"))
            if name:
                names.append(name)
        return names if names else ["llama3.2"]
    except Exception:
        return ["llama3.2"]


def route_message(user_message: str, model: str) -> RouteDecision:
    """Decide whether the prompt is a normal chat message or an image request."""
    try:
        resp = ollama.chat(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Classify whether the user wants a text reply ('chat') or wants an image/picture "
                        "generated ('image'). Return valid JSON matching the schema."
                    ),
                },
                {"role": "user", "content": user_message},
            ],
            format=RouteDecision.model_json_schema(),
        )
        raw_content = resp["message"]["content"]
        return RouteDecision.model_validate_json(raw_content)
    except Exception:
        lowered = user_message.lower()
        triggers = ("draw ", "generate an image", "create an image", "paint ", "make a picture")
        if any(t in lowered for t in triggers):
            return RouteDecision(mode="image", image_prompt=user_message)
        return RouteDecision(mode="chat", image_prompt="")


def generate_chat_reply(history: list[dict], user_message: str, model: str) -> str:
    """Send conversation history + new message to local Ollama and return Aether's reply."""
    messages = [{"role": "system", "content": AETHER_SYSTEM_PROMPT}]

    for turn in history:
        role = turn.get("role")
        content = turn.get("content")
        if role in ("user", "assistant") and isinstance(content, str):
            messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": user_message})

    response = ollama.chat(model=model, messages=messages)
    return response["message"]["content"]
