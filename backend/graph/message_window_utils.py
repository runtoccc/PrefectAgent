from __future__ import annotations

from typing import Sequence

from langchain_core.messages import BaseMessage


def extract_message_user_round(message: BaseMessage) -> int | None:
    additional_kwargs = message.additional_kwargs or {}
    user_round = additional_kwargs.get("user_round")
    return user_round if isinstance(user_round, int) else None


def limit_messages_to_recent_user_rounds(
    messages: Sequence[BaseMessage],
    max_rounds: int = 2,
) -> list[BaseMessage]:
    normalized_messages = list(messages)
    if max_rounds < 1:
        return [
            message
            for message in normalized_messages
            if extract_message_user_round(message) is None
        ]

    ordered_rounds: list[int] = []
    for message in normalized_messages:
        message_user_round = extract_message_user_round(message)
        if message_user_round is None:
            continue
        if ordered_rounds and ordered_rounds[-1] == message_user_round:
            continue
        ordered_rounds.append(message_user_round)

    if len(ordered_rounds) <= max_rounds:
        return normalized_messages

    retained_rounds = set(ordered_rounds[-max_rounds:])
    trimmed_messages: list[BaseMessage] = []
    for message in normalized_messages:
        message_user_round = extract_message_user_round(message)
        if message_user_round is None or message_user_round in retained_rounds:
            trimmed_messages.append(message)
    return trimmed_messages
