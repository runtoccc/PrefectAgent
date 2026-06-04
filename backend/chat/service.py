from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from langchain_core.messages import BaseMessage
from sqlalchemy.exc import IntegrityError

from chat.models import ChatConversation
from chat.repository import ChatRepository
from chat.schemas import (
    ChatConversationMappingRequest,
    ChatRequest,
    ChatRequestType,
    GraphConfig,
    RetryResolution,
)

# Allow normal main-graph + KG-subgraph multi-step execution to finish,
# while still capping abnormal loops before they grow unbounded.
GRAPH_RECURSION_LIMIT = 24


def _extract_message_user_round(message: Any) -> int | None:
    if isinstance(message, BaseMessage):
        additional_kwargs = message.additional_kwargs or {}
        user_round = additional_kwargs.get("user_round")
        return user_round if isinstance(user_round, int) else None

    if isinstance(message, dict):
        additional_kwargs = message.get("additional_kwargs")
        if isinstance(additional_kwargs, dict):
            user_round = additional_kwargs.get("user_round")
            return user_round if isinstance(user_round, int) else None

    return None


def _filter_messages_by_user_round(
    messages: Any,
    user_round: int,
) -> list[BaseMessage]:
    if not isinstance(messages, list):
        return []

    matched_messages: list[BaseMessage] = []
    for message in messages:
        if isinstance(message, BaseMessage) and _extract_message_user_round(message) == user_round:
            matched_messages.append(message)

    return matched_messages


async def _find_snapshot_by_user_round(
    graph: Any,
    thread_id: str,
    user_round: int,
) -> Any | None:
    config = {"configurable": {"thread_id": thread_id}}
    async for snapshot in graph.aget_state_history(config):
        if snapshot.values.get("user_round") == user_round:
            return snapshot
    return None


async def _find_context_checkpoint_id_by_user_round(
    graph: Any,
    thread_id: str,
    user_round: int,
) -> str | None:
    snapshot = await _find_snapshot_by_user_round(graph, thread_id, user_round)
    if snapshot is None:
        return None
    configurable = snapshot.config.get("configurable", {})
    checkpoint_id = configurable.get("checkpoint_id")
    return checkpoint_id if isinstance(checkpoint_id, str) else None


async def build_graph_config_for_run_or_restart(
    graph: Any,
    payload: ChatRequest,
) -> GraphConfig:
    if payload.type == ChatRequestType.RUN:
        return {
            "configurable": {
                "thread_id": str(payload.conversation_id),
                "checkpoint_id": None,
            },
            "recursion_limit": GRAPH_RECURSION_LIMIT,
        }

    if payload.type != ChatRequestType.RESTART:
        raise ValueError("当前函数只处理 type=run 或 type=restart。")

    if payload.inherit is None:
        raise ValueError("type=restart 时必须传 inherit。")

    checkpoint_id = await _find_context_checkpoint_id_by_user_round(
        graph,
        str(payload.inherit.source_conversation_id),
        payload.inherit.source_user_round,
    )
    if checkpoint_id is None:
        raise ValueError("未找到 restart 对应的历史 checkpoint。")

    return {
        "configurable": {
            "thread_id": str(payload.inherit.source_conversation_id),
            "checkpoint_id": checkpoint_id,
        },
        "recursion_limit": GRAPH_RECURSION_LIMIT,
    }


async def build_retry_messages_or_graph_config(
    graph: Any,
    payload: ChatRequest,
) -> RetryResolution:
    if payload.type != ChatRequestType.RETRY:
        raise ValueError("当前函数只处理 type=retry。")

    if payload.user_round is None:
        raise ValueError("type=retry 时必须传 user_round。")

    thread_id = str(payload.conversation_id)
    next_round_snapshot = await _find_snapshot_by_user_round(
        graph,
        thread_id,
        payload.user_round + 1,
    )
    if next_round_snapshot is not None:
        return {
            "mode": "messages",
            "messages": _filter_messages_by_user_round(
                next_round_snapshot.values.get("messages"),
                payload.user_round,
            ),
        }

    current_round_snapshot = await _find_snapshot_by_user_round(
        graph,
        thread_id,
        payload.user_round,
    )
    if current_round_snapshot is None:
        raise ValueError("未找到 retry 对应的历史 checkpoint。")

    checkpoint_id = current_round_snapshot.config["configurable"].get("checkpoint_id")
    if not checkpoint_id:
        raise ValueError("retry 对应的历史 checkpoint_id 不存在。")

    return {
        "mode": "config",
        "config": {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_id": checkpoint_id,
            },
            "recursion_limit": GRAPH_RECURSION_LIMIT,
        },
    }


class ChatService:
    def __init__(self, repository: ChatRepository) -> None:
        self.repository = repository

    async def create_conversation_mapping(
        self,
        payload: ChatConversationMappingRequest,
    ) -> ChatConversation:
        return await self._create_conversation_mapping(payload)

    async def handle_chat_request(self, payload: ChatRequest) -> ChatConversation:
        conversation = await self.repository.get_conversation_by_user(
            conversation_id=payload.conversation_id,
            user_id=payload.user_id,
        )
        if conversation is None:
            raise ValueError("当前会话不存在，或不属于当前用户。")
        return conversation

    async def _create_conversation_mapping(
        self,
        payload: ChatConversationMappingRequest,
    ) -> ChatConversation:
        conversation_id = payload.conversation_id
        while True:
            conversation_id = await self._resolve_available_conversation_id(conversation_id)
            try:
                conversation = await self.repository.create_conversation(
                    conversation_id=conversation_id,
                    user_id=payload.user_id,
                )
                await self.repository.commit()
                return conversation
            except IntegrityError:
                await self.repository.rollback()
                conversation_id = uuid4()

    async def _resolve_available_conversation_id(self, conversation_id: UUID) -> UUID:
        if not await self.repository.conversation_exists(conversation_id=conversation_id):
            return conversation_id

        new_conversation_id = uuid4()
        while await self.repository.conversation_exists(conversation_id=new_conversation_id):
            new_conversation_id = uuid4()
        return new_conversation_id
