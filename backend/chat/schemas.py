from enum import Enum
from typing import Literal, TypedDict
from uuid import UUID

from langchain_core.messages import BaseMessage
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ChatRequestType(str, Enum):
    RUN = "run"
    RETRY = "retry"
    RESTART = "restart"


class ChatInheritContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_conversation_id: UUID
    source_user_round: int = Field(ge=1)


class ChatConversationMappingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    conversation_id: UUID


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    user_id: UUID
    conversation_id: UUID
    user_round: int | None = Field(default=None, ge=1)
    message: str = Field(min_length=1)
    type: ChatRequestType
    inherit: ChatInheritContext | None = None

    @model_validator(mode="after")
    def validate_request_semantics(self) -> "ChatRequest":
        if self.type == ChatRequestType.RUN:
            if self.user_round is not None:
                raise ValueError("type=run 时不允许传 user_round。")
            if self.inherit is not None:
                raise ValueError("type=run 时不允许传 inherit。")
            return self

        if self.type == ChatRequestType.RETRY:
            if self.user_round is None:
                raise ValueError("type=retry 时必须传 user_round。")
            if self.inherit is not None:
                raise ValueError("type=retry 时不允许传 inherit。")
            return self

        if self.type == ChatRequestType.RESTART:
            if self.user_round is None:
                raise ValueError("type=restart 时必须传 user_round。")
            if self.inherit is None:
                raise ValueError("type=restart 时必须传 inherit。")

        return self


class GraphConfig(TypedDict):
    configurable: dict[str, str | None]
    recursion_limit: int


class RetryMessagesResult(TypedDict):
    mode: Literal["messages"]
    messages: list[BaseMessage]


class RetryConfigResult(TypedDict):
    mode: Literal["config"]
    config: GraphConfig


RetryResolution = RetryMessagesResult | RetryConfigResult
