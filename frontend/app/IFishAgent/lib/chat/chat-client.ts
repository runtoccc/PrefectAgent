"use client";

import { createParser, type EventSourceMessage } from "eventsource-parser";

import type {
  ChatAgentRequest,
  ChatSseEvent,
  ConversationInitRequest,
  ConversationInitResponse,
} from "@/app/IFishAgent/types/chat/chat";

type StreamChatResponseOptions = {
  token: string;
  payload: ChatAgentRequest;
  onEvent: (event: ChatSseEvent) => void;
};

export class ChatRequestError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ChatRequestError";
    this.status = status;
  }
}

function buildAuthHeaders(token: string) {
  return {
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
  };
}

export async function initializeConversation(token: string, payload: ConversationInitRequest) {
  const response = await fetch("/IFishAgent/api/chat/session", {
    method: "POST",
    headers: buildAuthHeaders(token),
    body: JSON.stringify(payload),
  });

  const data = (await response.json()) as ConversationInitResponse | { detail?: string };

  if (!response.ok) {
    throw new ChatRequestError("detail" in data ? data.detail ?? "会话初始化失败" : "会话初始化失败", response.status);
  }

  return data as ConversationInitResponse;
}

export async function streamChatResponse({ token, payload, onEvent }: StreamChatResponseOptions) {
  const response = await fetch("/IFishAgent/api/chat/agent", {
    method: "POST",
    headers: {
      ...buildAuthHeaders(token),
      Accept: "text/event-stream",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const errorData = (await response.json().catch(() => ({ detail: "聊天请求失败" }))) as { detail?: string };
    throw new ChatRequestError(errorData.detail ?? "聊天请求失败", response.status);
  }

  if (!response.body) {
    throw new Error("未收到可读取的流式响应。");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();

  const parser = createParser({
    onEvent(event: EventSourceMessage) {
      if (!event.data) {
        return;
      }

      const payload = JSON.parse(event.data) as Record<string, unknown>;
      const normalizedPayload = {
        ...payload,
        event: typeof payload.event === "string" ? payload.event : event.event || payload.event,
      };

      onEvent(normalizedPayload as ChatSseEvent);
    },
  });

  while (true) {
    const { done, value } = await reader.read();

    if (done) {
      break;
    }

    parser.feed(decoder.decode(value, { stream: true }));
  }
}
