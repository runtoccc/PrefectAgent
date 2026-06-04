from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

from pydantic import ConfigDict, Field, PrivateAttr

from langchain_core.callbacks.manager import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    ChatMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool


class ChatDeepSeek(BaseChatModel):
    """DeepSeek chat model with streamed reasoning support for LangGraph."""

    model_name: str = Field(alias="model")
    api_key: str
    base_url: str
    temperature: float = 0.2
    max_tokens: int | None = None
    timeout: float = 60.0
    streaming: bool = True
    reasoning_effort: str = "high"
    thinking: str = "enabled"
    model_kwargs: dict[str, Any] = Field(default_factory=dict)

    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        populate_by_name=True,
    )

    _client: Any = PrivateAttr(default=None)
    _async_client: Any = PrivateAttr(default=None)

    @property
    def _llm_type(self) -> str:
        return "deepseek-chat"

    @property
    def _identifying_params(self) -> dict[str, Any]:
        return {
            "model_name": self.model_name,
            "base_url": self.base_url,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "reasoning_effort": self.reasoning_effort,
            "thinking": self.thinking,
        }

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: Any = None,
        **kwargs: Any,
    ) -> Any:
        formatted_tools = [convert_to_openai_tool(tool) for tool in tools]
        bound_kwargs = {"tools": formatted_tools, **kwargs}
        if tool_choice is not None:
            bound_kwargs["tool_choice"] = tool_choice
        return self.bind(**bound_kwargs)

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as exc:
                raise ImportError(
                    "ChatDeepSeek 依赖 openai SDK，请先安装 `openai`。"
                ) from exc

            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url.strip(),
                timeout=self.timeout,
            )
        return self._client

    def _get_async_client(self) -> Any:
        if self._async_client is None:
            try:
                from openai import AsyncOpenAI
            except ImportError as exc:
                raise ImportError(
                    "ChatDeepSeek 依赖 openai SDK，请先安装 `openai`。"
                ) from exc

            self._async_client = AsyncOpenAI(
                api_key=self.api_key,
                base_url=self.base_url.strip(),
                timeout=self.timeout,
            )
        return self._async_client

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        payload = self._build_request_payload(messages, stop=stop, stream=False, **kwargs)
        response = self._get_client().chat.completions.create(**payload)
        return self._response_to_chat_result(response)

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        chunks: list[ChatGenerationChunk] = []

        async for chunk in self._astream(
            messages,
            stop=stop,
            run_manager=run_manager,
            **kwargs,
        ):
            chunks.append(chunk)

        return self._chat_result_from_stream_chunks(chunks)

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        payload = self._build_request_payload(messages, stop=stop, stream=True, **kwargs)
        response = self._get_client().chat.completions.create(**payload)
        
        for raw_chunk in response:
            (
                content_delta,
                reasoning_delta,
                tool_call_chunks,
                generation_info,
            ) = self._parse_stream_chunk(raw_chunk)

            if reasoning_delta:
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        additional_kwargs={"reasoning_content": reasoning_delta},
                    ),
                    generation_info=generation_info,
                )

            if content_delta or tool_call_chunks:
                chat_chunk = ChatGenerationChunk(
                    message=AIMessageChunk(
                        content=content_delta,
                        tool_call_chunks=tool_call_chunks,
                    ),
                    generation_info=generation_info,
                )
                if run_manager:
                    run_manager.on_llm_new_token(content_delta or "", chunk=chat_chunk)
                yield chat_chunk

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        payload = self._build_request_payload(messages, stop=stop, stream=True, **kwargs)
        response = await self._get_async_client().chat.completions.create(**payload)

        async for raw_chunk in response:
            (
                content_delta,
                reasoning_delta,
                tool_call_chunks,
                generation_info,
            ) = self._parse_stream_chunk(raw_chunk)

            if reasoning_delta:
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        additional_kwargs={"reasoning_content": reasoning_delta},
                    ),
                    generation_info=generation_info,
                )

            if content_delta or tool_call_chunks:
                chat_chunk = ChatGenerationChunk(
                    message=AIMessageChunk(
                        content=content_delta,
                        tool_call_chunks=tool_call_chunks,
                    ),
                    generation_info=generation_info,
                )
                # if run_manager:
                #     await run_manager.on_llm_new_token(
                #         content_delta or "",
                #         chunk=chat_chunk,
                #     )
                yield chat_chunk

    def _build_request_payload(
        self,
        messages: Sequence[BaseMessage],
        *, 
        stop: Sequence[str] | None,
        stream: bool,
        **kwargs: Any,
    ) -> dict[str, Any]:
        extra_body = self._merge_dicts(
            {"thinking": {"type": self.thinking}} if self.thinking else {},
            self.model_kwargs.get("extra_body"),
            kwargs.get("extra_body"),
        )

        payload = {
            "model": self.model_name,
            "messages": [self._convert_message(message) for message in messages],
            "temperature": self.temperature,
            "stream": stream,
            "reasoning_effort": self.reasoning_effort,
            "max_tokens": self.max_tokens,
            **self.model_kwargs,
            **kwargs,
        }
        payload["stream"] = stream
        payload["extra_body"] = extra_body or None

        if stop:
            payload["stop"] = list(stop)

        return {key: value for key, value in payload.items() if value not in (None, {}, [])}

    def _convert_message(self, message: BaseMessage) -> dict[str, Any]:
        content = self._stringify_content(message.content)

        if isinstance(message, SystemMessage):
            return {"role": "system", "content": content}

        if isinstance(message, HumanMessage):
            return {"role": "user", "content": content}

        if isinstance(message, ToolMessage):
            payload = {
                "role": "tool",
                "content": content,
                "tool_call_id": message.tool_call_id,
            }
            if message.name:
                payload["name"] = message.name
            return payload

        if isinstance(message, AIMessage):
            payload: dict[str, Any] = {
                "role": "assistant",
                "content": content,
            }
            reasoning_content = self._extract_reasoning_from_message(message)
            if reasoning_content:
                payload["reasoning_content"] = reasoning_content
            if message.tool_calls:
                payload["tool_calls"] = [
                    {
                        "id": tool_call.get("id"),
                        "type": "function",
                        "function": {
                            "name": tool_call["name"],
                            "arguments": self._stringify_tool_arguments(
                                tool_call.get("args", {})
                            ),
                        },
                    }
                    for tool_call in message.tool_calls
                ]
            return payload

        if isinstance(message, ChatMessage):
            return {"role": message.role, "content": content}

        raise TypeError(f"暂不支持的消息类型: {type(message)!r}")

    def _response_to_chat_result(self, response: Any) -> ChatResult:
        choice = self._first_choice(response)
        message = self._get_value(choice, "message", {})
        content = self._extract_text(self._get_value(message, "content", ""))
        reasoning_content = self._extract_reasoning_from_payload(message)
        raw_tool_calls = self._extract_raw_tool_calls(message)
        tool_calls, invalid_tool_calls = self._normalize_tool_calls(raw_tool_calls)
        finish_reason = self._get_value(choice, "finish_reason")
        usage = self._get_value(response, "usage")
        usage_payload = self._to_plain_dict(usage) if usage else None
        usage_metadata = self._normalize_usage_metadata(usage)

        ai_message = AIMessage(
            content=content,
            tool_calls=tool_calls,
            invalid_tool_calls=invalid_tool_calls,
            usage_metadata=usage_metadata,
            additional_kwargs=(
                {"reasoning_content": reasoning_content} if reasoning_content else {}
            ),
            response_metadata={
                key: value
                for key, value in {
                    "finish_reason": finish_reason,
                    "reasoning_content": reasoning_content,
                    "tool_calls": raw_tool_calls or None,
                    "usage": usage_payload,
                }.items()
                if value is not None
            },
        )

        generation = ChatGeneration(
            message=ai_message,
            generation_info={"finish_reason": finish_reason},
        )

        llm_output = {
            key: value
            for key, value in {
                "model_name": self._get_value(response, "model"),
                "usage": usage_payload,
            }.items()
            if value is not None
        }

        return ChatResult(generations=[generation], llm_output=llm_output)

    def _chat_result_from_stream_chunks(
        self, chunks: Sequence[ChatGenerationChunk]
    ) -> ChatResult:
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_call_chunk_parts: list[dict[str, Any]] = []
        last_generation_info: dict[str, Any] = {}
        usage_payload: dict[str, Any] | None = None

        for chunk in chunks:
            if chunk.message.content:
                content_parts.append(str(chunk.message.content))

            reasoning_delta = chunk.message.additional_kwargs.get("reasoning_content")
            if reasoning_delta:
                reasoning_parts.append(str(reasoning_delta))

            if chunk.message.tool_call_chunks:
                tool_call_chunk_parts.extend(chunk.message.tool_call_chunks)

            if chunk.generation_info:
                last_generation_info.update(chunk.generation_info)
                chunk_usage = chunk.generation_info.get("usage")
                if isinstance(chunk_usage, dict):
                    usage_payload = chunk_usage

        raw_tool_calls = self._merge_tool_call_chunks(tool_call_chunk_parts)
        tool_calls, invalid_tool_calls = self._normalize_tool_calls(raw_tool_calls)
        reasoning_content = "".join(reasoning_parts)
        finish_reason = last_generation_info.get("finish_reason")
        usage_metadata = self._normalize_usage_metadata(usage_payload)

        ai_message = AIMessage(
            content="".join(content_parts),
            tool_calls=tool_calls,
            invalid_tool_calls=invalid_tool_calls,
            usage_metadata=usage_metadata,
            additional_kwargs=(
                {"reasoning_content": reasoning_content} if reasoning_content else {}
            ),
            response_metadata={
                key: value
                for key, value in {
                    "finish_reason": finish_reason,
                    "reasoning_content": reasoning_content or None,
                    "tool_calls": raw_tool_calls or None,
                    "usage": usage_payload,
                }.items()
                if value is not None
            },
        )

        generation = ChatGeneration(
            message=ai_message,
            generation_info={
                key: value
                for key, value in {"finish_reason": finish_reason}.items()
                if value is not None
            },
        )

        return ChatResult(
            generations=[generation],
            llm_output={
                key: value
                for key, value in {
                    "model_name": self.model_name,
                    "usage": usage_payload,
                }.items()
                if value is not None
            },
        )

    def _parse_stream_chunk(
        self, raw_chunk: Any
    ) -> tuple[str, str, list[dict[str, Any]], dict[str, Any]]:
        choice = self._first_choice(raw_chunk, default={})
        delta = self._get_value(choice, "delta", {})
        content_delta = self._extract_text(self._get_value(delta, "content", ""))
        reasoning_delta = self._extract_reasoning_from_payload(delta)
        tool_call_chunks = self._extract_tool_call_chunks(delta)
        finish_reason = self._get_value(choice, "finish_reason")
        usage = self._extract_usage(raw_chunk)

        generation_info = {
            key: value
            for key, value in {
                "finish_reason": finish_reason,
                "tool_calls": self._extract_raw_tool_calls(delta) or None,
                "usage": usage,
            }.items()
            if value is not None
        }
        return content_delta, reasoning_delta, tool_call_chunks, generation_info

    def _extract_reasoning_from_message(self, message: AIMessage) -> str:
        additional = message.additional_kwargs or {}
        metadata = message.response_metadata or {}
        return (
            additional.get("reasoning_content")
            or additional.get("reasoning")
            or metadata.get("reasoning_content")
            or ""
        )

    def _extract_reasoning_from_payload(self, payload: Any) -> str:
        direct_reasoning = self._get_value(payload, "reasoning_content")
        if direct_reasoning:
            return self._extract_text(direct_reasoning)

        model_extra = self._get_value(payload, "model_extra", {})
        if model_extra and isinstance(model_extra, dict):
            return self._extract_text(model_extra.get("reasoning_content", ""))

        return ""

    def _extract_raw_tool_calls(self, payload: Any) -> list[Any]:
        tool_calls = self._get_value(payload, "tool_calls", [])
        return list(tool_calls or [])

    def _extract_usage(self, payload: Any) -> dict[str, Any] | None:
        usage = self._get_value(payload, "usage")
        if not usage:
            return None
        usage_payload = self._to_plain_dict(usage)
        return usage_payload or None

    def _normalize_usage_metadata(self, usage: Any) -> dict[str, Any] | None:
        usage_payload = self._to_plain_dict(usage)
        if not usage_payload:
            return None

        input_tokens = usage_payload.get("input_tokens", usage_payload.get("prompt_tokens"))
        output_tokens = usage_payload.get(
            "output_tokens", usage_payload.get("completion_tokens")
        )
        total_tokens = usage_payload.get("total_tokens")

        if total_tokens is None and (
            isinstance(input_tokens, int) or isinstance(output_tokens, int)
        ):
            total_tokens = (input_tokens or 0) + (output_tokens or 0)

        input_details = (
            usage_payload.get("input_token_details")
            or usage_payload.get("prompt_tokens_details")
        )
        output_details = (
            usage_payload.get("output_token_details")
            or usage_payload.get("completion_tokens_details")
        )

        normalized = {
            key: value
            for key, value in {
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": total_tokens,
                "input_token_details": input_details,
                "output_token_details": output_details,
            }.items()
            if value is not None
        }
        return normalized or None

    def _normalize_tool_calls(
        self, raw_tool_calls: Sequence[Any]
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        tool_calls: list[dict[str, Any]] = []
        invalid_tool_calls: list[dict[str, Any]] = []

        for raw_tool_call in raw_tool_calls:
            tool_call = self._to_plain_dict(raw_tool_call)
            function_payload = self._to_plain_dict(tool_call.get("function"))
            arguments = function_payload.get("arguments", {})

            try:
                parsed_arguments = self._parse_tool_arguments(arguments)
            except ValueError as exc:
                invalid_tool_calls.append(
                    {
                        "name": function_payload.get("name", ""),
                        "args": arguments if isinstance(arguments, str) else json.dumps(arguments),
                        "id": tool_call.get("id"),
                        "error": str(exc),
                        "type": "invalid_tool_call",
                    }
                )
                continue

            tool_calls.append(
                {
                    "name": function_payload.get("name", ""),
                    "args": parsed_arguments,
                    "id": tool_call.get("id"),
                    "type": "tool_call",
                }
            )

        return tool_calls, invalid_tool_calls

    def _extract_tool_call_chunks(self, payload: Any) -> list[dict[str, Any]]:
        raw_tool_calls = self._extract_raw_tool_calls(payload)
        chunks: list[dict[str, Any]] = []

        for raw_tool_call in raw_tool_calls:
            tool_call = self._to_plain_dict(raw_tool_call)
            function_payload = self._to_plain_dict(tool_call.get("function"))
            chunk = {
                "name": function_payload.get("name"),
                "args": self._stringify_tool_arguments(
                    function_payload.get("arguments", "")
                ),
                "id": tool_call.get("id"),
                "index": tool_call.get("index"),
                "type": "tool_call_chunk",
            }
            chunks.append(
                {
                    key: value
                    for key, value in chunk.items()
                    if value is not None
                }
            )

        return chunks

    def _merge_tool_call_chunks(
        self, tool_call_chunks: Sequence[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        merged_by_key: dict[str, dict[str, Any]] = {}
        ordered_keys: list[str] = []
        next_fallback_index = 0

        for chunk in tool_call_chunks:
            key = self._tool_call_chunk_key(chunk, next_fallback_index)
            if key.startswith("fallback:"):
                next_fallback_index += 1

            if key not in merged_by_key:
                merged_by_key[key] = {
                    "id": chunk.get("id"),
                    "index": chunk.get("index"),
                    "type": "function",
                    "function": {
                        "name": chunk.get("name") or "",
                        "arguments": chunk.get("args") or "",
                    },
                }
                ordered_keys.append(key)
                continue

            merged_tool_call = merged_by_key[key]
            merged_function = merged_tool_call["function"]

            if chunk.get("name"):
                merged_function["name"] = chunk["name"]

            if chunk.get("args"):
                merged_function["arguments"] += chunk["args"]

            if chunk.get("id") and not merged_tool_call.get("id"):
                merged_tool_call["id"] = chunk["id"]

            if chunk.get("index") is not None and merged_tool_call.get("index") is None:
                merged_tool_call["index"] = chunk["index"]

        return [merged_by_key[key] for key in ordered_keys]

    def _tool_call_chunk_key(self, chunk: dict[str, Any], fallback_index: int) -> str:
        index = chunk.get("index")
        if index is not None:
            return f"index:{index}"

        tool_call_id = chunk.get("id")
        if tool_call_id:
            return f"id:{tool_call_id}"

        return f"fallback:{fallback_index}"

    def _parse_tool_arguments(self, arguments: Any) -> dict[str, Any]:
        if isinstance(arguments, dict):
            return arguments

        if isinstance(arguments, str):
            stripped_arguments = arguments.strip()
            if not stripped_arguments:
                return {}
            parsed_arguments = json.loads(stripped_arguments)
            if isinstance(parsed_arguments, dict):
                return parsed_arguments
            raise ValueError("tool call arguments 不是 JSON object。")

        raise ValueError("tool call arguments 类型不受支持。")

    def _first_choice(self, payload: Any, default: Any = None) -> Any:
        choices = self._get_value(payload, "choices", default or [])
        return choices[0] if choices else default

    def _get_value(self, payload: Any, key: str, default: Any = None) -> Any:
        if payload is None:
            return default
        if isinstance(payload, dict):
            return payload.get(key, default)
        return getattr(payload, key, default)

    def _to_plain_dict(self, payload: Any) -> dict[str, Any]:
        if payload is None:
            return {}
        if isinstance(payload, dict):
            return payload
        if hasattr(payload, "model_dump"):
            return payload.model_dump(exclude_none=True)
        return dict(payload)

    def _extract_text(self, value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, str):
            return value
        if isinstance(value, list):
            parts: list[str] = []
            for item in value:
                if isinstance(item, str):
                    parts.append(item)
                    continue
                if isinstance(item, dict):
                    text = item.get("text")
                    if text:
                        parts.append(str(text))
            return "".join(parts)
        return str(value)

    def _stringify_content(self, content: Any) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return json.dumps(content, ensure_ascii=False)
        if content is None:
            return ""
        return str(content)

    def _stringify_tool_arguments(self, arguments: Any) -> str:
        if isinstance(arguments, str):
            return arguments
        return json.dumps(arguments, ensure_ascii=False)

    def _merge_dicts(self, *values: Any) -> dict[str, Any]:
        merged: dict[str, Any] = {}
        for value in values:
            if not isinstance(value, dict):
                continue
            for key, item in value.items():
                if (
                    key in merged
                    and isinstance(merged[key], dict)
                    and isinstance(item, dict)
                ):
                    merged[key] = self._merge_dicts(merged[key], item)
                else:
                    merged[key] = item
        return merged


def create_chat_deepseek_from_settings(settings: Any) -> ChatDeepSeek:
    """Create a reusable DeepSeek model from the global settings object."""

    return ChatDeepSeek(
        model=settings.model.model,
        api_key=settings.model.api_key,
        base_url=settings.model.base_url,
        temperature=settings.model.temperature,
        max_tokens=settings.model.max_tokens,
        timeout=settings.model.timeout_seconds,
        streaming=settings.model.stream,
        reasoning_effort=settings.model.reasoning_effort,
        thinking=settings.model.thinking,
    )
