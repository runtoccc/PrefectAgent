from __future__ import annotations

from typing import Any

from core.config import Settings, get_settings
from graph.ChatDeepseek import ChatDeepSeek, create_chat_deepseek_from_settings


def get_chat_model(
    settings: Settings | None = None,
    **overrides: Any,
) -> ChatDeepSeek:
    """Build the default DeepSeek chat model from application settings."""

    resolved_settings = settings or get_settings()
    model = create_chat_deepseek_from_settings(resolved_settings)

    if overrides:
        return model.model_copy(update=overrides)

    return model
