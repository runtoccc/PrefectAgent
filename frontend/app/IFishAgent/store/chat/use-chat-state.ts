"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { loadAuthSession, refreshAuthSession } from "@/app/IFishAgent/lib/auth/auth-storage";
import { ChatRequestError, initializeConversation, streamChatResponse } from "@/app/IFishAgent/lib/chat/chat-client";
import { loadChatStorage, saveChatStorage } from "@/app/IFishAgent/lib/storage/chat-storage";
import type { ChatConversation, ChatMessage, ChatNodeToolLog, ChatSseEvent, ChatStorageState } from "@/app/IFishAgent/types/chat/chat";

const answerSourceNodeNames = new Set(["kg_finalize", "general_qa"]);

function createLocalMessageId(prefix: string) {
  return `${prefix}-${crypto.randomUUID()}`;
}

function createConversationId() {
  return crypto.randomUUID();
}

function deriveConversationTitle(message: string) {
  const normalized = message.trim().replace(/\s+/g, " ");
  return normalized.slice(0, 18) || "新聊天";
}

function createConversation(withWelcomeMessage = true): ChatConversation {
  return {
    id: createConversationId(),
    title: withWelcomeMessage ? "欢迎使用 IFishAgent" : "新聊天",
    updatedAt: new Date().toISOString(),
    messages: [],
    initialized: false,
    lastUserRound: null,
    isDraft: !withWelcomeMessage,
  };
}

function createInitialState(): ChatStorageState {
  const conversation = createConversation(false);

  return {
    activeConversationId: conversation.id,
    conversations: [conversation],
  };
}

function getInitialState() {
  const storedState = loadChatStorage();
  return storedState?.conversations?.length ? storedState : createInitialState();
}

function updateConversation(
  conversations: ChatConversation[],
  conversationId: string,
  updater: (conversation: ChatConversation) => ChatConversation,
) {
  return conversations.map((conversation) =>
    conversation.id === conversationId ? updater(conversation) : conversation,
  );
}

function sortConversations(conversations: ChatConversation[]) {
  return [...conversations].sort((left, right) => right.updatedAt.localeCompare(left.updatedAt));
}

function findReusableDraftConversation(conversations: ChatConversation[]) {
  return conversations.find(isEphemeralConversation);
}

function isEphemeralConversation(conversation: ChatConversation) {
  return conversation.messages.length === 0 && !conversation.initialized && conversation.isDraft !== false;
}

function createPersistedState(state: ChatStorageState): ChatStorageState {
  const conversations = sortConversations(state.conversations.filter((conversation) => !isEphemeralConversation(conversation)));
  const activeConversationId =
    conversations.find((conversation) => conversation.id === state.activeConversationId)?.id ?? conversations[0]?.id ?? null;

  return {
    activeConversationId,
    conversations,
  };
}

function getFallbackConversationState(conversations: ChatConversation[], deletedConversationId: string): ChatStorageState {
  const remainingConversations = conversations.filter((conversation) => conversation.id !== deletedConversationId);

  if (remainingConversations.length === 0) {
    return createInitialState();
  }

  const sortedConversations = sortConversations(remainingConversations);

  return {
    activeConversationId: sortedConversations[0].id,
    conversations: sortedConversations,
  };
}

export function useChatState() {
  const [chatState, setChatState] = useState<ChatStorageState>(createInitialState);
  const [draft, setDraft] = useState("");
  const [hydrated, setHydrated] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const activeStreamConversationRef = useRef<string | null>(null);

  useEffect(() => {
    const storedState = getInitialState();

    queueMicrotask(() => {
      setChatState(storedState);
      setHydrated(true);
    });

    return () => {
      activeStreamConversationRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!hydrated) {
      return;
    }

    saveChatStorage(createPersistedState(chatState));
  }, [chatState, hydrated]);

  const conversations = useMemo(() => sortConversations(chatState.conversations), [chatState.conversations]);
  const historyConversations = useMemo(
    () => conversations.filter((conversation) => !isEphemeralConversation(conversation)),
    [conversations],
  );

  const activeConversation = useMemo(
    () => conversations.find((conversation) => conversation.id === chatState.activeConversationId) ?? conversations[0] ?? null,
    [chatState.activeConversationId, conversations],
  );

  const setActiveConversationId = useCallback((conversationId: string) => {
    setChatState((currentState) => {
      if (currentState.activeConversationId === conversationId) {
        return currentState;
      }

      const nextConversations = currentState.conversations.filter(
        (conversation) => !(conversation.id === currentState.activeConversationId && isEphemeralConversation(conversation)),
      );

      return {
        activeConversationId: conversationId,
        conversations: nextConversations,
      };
    });
  }, []);

  const createNewChat = useCallback(() => {
    if (isStreaming) {
      return;
    }

    setChatState((currentState) => {
      const reusableConversation = findReusableDraftConversation(currentState.conversations);

      if (reusableConversation) {
        return {
          ...currentState,
          activeConversationId: reusableConversation.id,
        };
      }

      const conversation = createConversation(false);

      return {
        activeConversationId: conversation.id,
        conversations: [conversation, ...currentState.conversations],
      };
    });
  }, [isStreaming]);

  const deleteConversation = useCallback(
    (conversationId: string) => {
      if (isStreaming || activeStreamConversationRef.current === conversationId) {
        return;
      }

      setChatState((currentState) => {
        const conversationExists = currentState.conversations.some((conversation) => conversation.id === conversationId);

        if (!conversationExists) {
          return currentState;
        }

        if (currentState.activeConversationId !== conversationId) {
          const remainingConversations = currentState.conversations.filter((conversation) => conversation.id !== conversationId);

          return {
            ...currentState,
            conversations: sortConversations(remainingConversations),
          };
        }

        return getFallbackConversationState(currentState.conversations, conversationId);
      });
    },
    [isStreaming],
  );

  const sendMessage = useCallback(async () => {
    const content = draft.trim();

    if (!content || !activeConversation || isStreaming) {
      return;
    }

    const session = loadAuthSession();

    if (!session) {
      setChatState((currentState) => {
        const nextConversations = updateConversation(currentState.conversations, activeConversation.id, (conversation) => {
          const errorMessage: ChatMessage = {
            id: createLocalMessageId("error"),
            kind: "error",
            message: "请先登录后再发送消息。",
            errorType: "Unauthorized",
            createdAt: new Date().toISOString(),
            status: "done",
          };

          return {
            ...conversation,
            updatedAt: new Date().toISOString(),
            messages: [...conversation.messages, errorMessage],
            isDraft: false,
          };
        });

        return {
          ...currentState,
          conversations: sortConversations(nextConversations),
        };
      });

      return;
    }

    const userMessage: ChatMessage = {
      id: createLocalMessageId("message"),
      kind: "user",
      content,
      createdAt: new Date().toISOString(),
      status: "done",
    };
    const assistantMessageId = createLocalMessageId("assistant");
    const requestStartedAt = new Date().toISOString();
    let targetConversationId = activeConversation.id;
    let activeSession = session;

    setDraft("");
    setIsStreaming(true);
    activeStreamConversationRef.current = activeConversation.id;

    setChatState((currentState) => {
      const nextConversations = updateConversation(currentState.conversations, activeConversation.id, (conversation) => {
        const title = conversation.messages.length === 0 ? deriveConversationTitle(content) : conversation.title;

        return {
          ...conversation,
          title,
          updatedAt: requestStartedAt,
          messages: [...conversation.messages, userMessage],
          isDraft: false,
        };
      });

      return {
        ...currentState,
        conversations: sortConversations(nextConversations),
      };
    });

    const finalizeStreamingMessages = (conversation: ChatConversation): ChatConversation => ({
      ...conversation,
      messages: conversation.messages.map((message) =>
        message.kind === "node" && message.state === "running"
          ? {
              ...message,
              state: "done",
              endedAt: message.endedAt ?? new Date().toISOString(),
              status: "done",
            }
          : message.status === "streaming"
          ? {
              ...message,
              status: "done",
            }
          : message,
      ) as ChatMessage[],
    });

    const finalizeNodeMessages = (
      messages: ChatMessage[],
      timestamp: string,
      state: "done" | "error",
    ): ChatMessage[] =>
      messages.map((message) =>
        message.kind === "node" && message.state === "running"
          ? {
              ...message,
              state,
              endedAt: message.endedAt ?? timestamp,
              status: "done",
            }
          : message,
      );

    const appendOrUpdateAssistantMessage = (
      messages: ChatMessage[],
      contentChunk: string,
      timestamp: string,
    ): ChatMessage[] => {
      const existingIndex = messages.findIndex((message) => message.id === assistantMessageId);

      if (existingIndex === -1) {
        return [
          ...messages,
          {
            id: assistantMessageId,
            kind: "assistant",
            content: contentChunk,
            createdAt: timestamp,
            status: "streaming",
          },
        ];
      }

      const existingMessage = messages[existingIndex];

      if (existingMessage.kind !== "assistant") {
        return messages;
      }

      const updatedMessages: ChatMessage[] = [...messages];
      updatedMessages[existingIndex] = {
        ...existingMessage,
        content: `${existingMessage.content}${contentChunk}`,
        status: "streaming",
      };

      return updatedMessages;
    };

    const resolveNodeName = (
      event: Extract<
        ChatSseEvent,
        {
          event:
            | "node_start"
            | "node_end"
            | "on_chat_model_start"
            | "on_chat_model_stream"
            | "on_chat_model_end"
            | "on_tool_start"
            | "tool_start"
            | "on_tool_end"
            | "tool_end";
        }
      >,
    ) => event.node_name ?? ("name" in event ? event.name ?? null : null) ?? "unnamed_node";

    const resolveNodeRunId = (
      event: Extract<
        ChatSseEvent,
        {
          event:
            | "node_start"
            | "node_end"
            | "on_chat_model_start"
            | "on_chat_model_stream"
            | "on_chat_model_end"
            | "on_tool_start"
            | "tool_start"
            | "on_tool_end"
            | "tool_end";
        }
      >,
    ) => event.node_run_id ?? null;

    const resolveToolName = (event: Extract<ChatSseEvent, { event: "on_tool_start" | "tool_start" | "on_tool_end" | "tool_end" }>) =>
      event.name ?? event.tool_name ?? null;

    const resolveToolCallId = (
      event: Extract<ChatSseEvent, { event: "on_tool_start" | "tool_start" | "on_tool_end" | "tool_end" }>,
    ) => event.tool_call_id ?? null;

    const resolveToolInput = (event: Extract<ChatSseEvent, { event: "on_tool_start" | "tool_start" }>) =>
      event.tool_input ?? event.input ?? null;

    const resolveToolOutput = (event: Extract<ChatSseEvent, { event: "on_tool_end" | "tool_end" }>) =>
      event.tool_output ?? event.output ?? null;

    const upsertNodeToolLog = (
      tools: ChatNodeToolLog[],
      {
        toolName,
        toolCallId,
        timestamp,
        input,
        output,
        state,
      }: {
        toolName: string | null;
        toolCallId: string | null;
        timestamp: string;
        input?: unknown;
        output?: unknown;
        state: "running" | "done";
      },
    ): ChatNodeToolLog[] => {
      const existingIndex = [...tools]
        .reverse()
        .findIndex((tool) => (toolCallId ? tool.toolCallId === toolCallId : !tool.toolCallId && tool.name === toolName && tool.state === "running"));

      if (existingIndex === -1) {
        return [
          ...tools,
          {
            toolCallId,
            name: toolName,
            state,
            input,
            output,
            createdAt: timestamp,
          },
        ];
      }

      const actualIndex = tools.length - 1 - existingIndex;
      const updatedTools = [...tools];
      const existingTool = updatedTools[actualIndex];
      updatedTools[actualIndex] = {
        ...existingTool,
        name: toolName ?? existingTool.name,
        toolCallId: toolCallId ?? existingTool.toolCallId,
        state,
        input: input ?? existingTool.input,
        output: output ?? existingTool.output,
      };
      return updatedTools;
    };

    const upsertNodeMessage = (
      messages: ChatMessage[],
      {
        nodeName,
        nodeRunId,
        userRound,
        timestamp,
      }: {
        nodeName: string;
        nodeRunId: string | null;
        userRound: number;
        timestamp: string;
      },
      updater: (message: Extract<ChatMessage, { kind: "node" }>) => Extract<ChatMessage, { kind: "node" }>,
    ): ChatMessage[] => {
      const resolvedNodeRunId = nodeRunId ?? `${userRound}-${nodeName}`;
      const existingIndex = [...messages]
        .reverse()
        .findIndex(
          (message) =>
            message.kind === "node" &&
            message.userRound === userRound &&
            (nodeRunId ? message.nodeRunId === resolvedNodeRunId : message.nodeName === nodeName && message.state === "running"),
        );

      if (existingIndex === -1) {
        const nextNodeMessage = updater({
          id: createLocalMessageId("node"),
          kind: "node",
          nodeName,
          nodeRunId: resolvedNodeRunId,
          userRound,
          state: "running",
          reasoning: null,
          content: null,
          summary: undefined,
          tools: [],
          createdAt: timestamp,
          status: "streaming",
        });

        return [...messages, nextNodeMessage];
      }

      const actualIndex = messages.length - 1 - existingIndex;
      const existingMessage = messages[actualIndex];

      if (existingMessage.kind !== "node") {
        return messages;
      }

      const updatedMessages: ChatMessage[] = [...messages];
      updatedMessages[actualIndex] = updater(existingMessage);
      return updatedMessages;
    };

    const applyEvent = (event: ChatSseEvent) => {
      setChatState((currentState) => {
        const nextConversations = updateConversation(currentState.conversations, targetConversationId, (conversation) => {
          const baseConversation: ChatConversation = {
            ...conversation,
            updatedAt: event.timestamp,
            lastUserRound: event.user_round,
          };

          if (event.event === "node_start") {
            return {
              ...baseConversation,
              messages: upsertNodeMessage(
                baseConversation.messages,
                {
                  nodeName: resolveNodeName(event),
                  nodeRunId: resolveNodeRunId(event),
                  userRound: event.user_round,
                  timestamp: event.timestamp,
                },
                (message) => ({
                  ...message,
                  nodeName: resolveNodeName(event),
                  nodeRunId: resolveNodeRunId(event) ?? message.nodeRunId,
                  state: "running",
                  endedAt: undefined,
                  status: "streaming",
                }),
              ),
            };
          }

          if (event.event === "node_end") {
            return {
              ...baseConversation,
              messages: upsertNodeMessage(
                baseConversation.messages,
                {
                  nodeName: resolveNodeName(event),
                  nodeRunId: resolveNodeRunId(event),
                  userRound: event.user_round,
                  timestamp: event.timestamp,
                },
                (message) => ({
                  ...message,
                  nodeName: resolveNodeName(event),
                  nodeRunId: resolveNodeRunId(event) ?? message.nodeRunId,
                  state: "done",
                  summary: event.node_output,
                  endedAt: event.timestamp,
                  status: "done",
                }),
              ),
            };
          }

          if (event.event === "on_chat_model_stream") {
            const nodeName = resolveNodeName(event);

            if (answerSourceNodeNames.has(nodeName) && event.kind === "content") {
              return {
                ...baseConversation,
                messages: appendOrUpdateAssistantMessage(baseConversation.messages, event.content, event.timestamp),
              };
            }

            return {
              ...baseConversation,
              messages: upsertNodeMessage(
                baseConversation.messages,
                {
                  nodeName,
                  nodeRunId: resolveNodeRunId(event),
                  userRound: event.user_round,
                  timestamp: event.timestamp,
                },
                (message) => ({
                  ...message,
                  state: "running",
                  reasoning: event.kind === "reasoning" ? `${message.reasoning ?? ""}${event.content}` : message.reasoning,
                  content:
                    answerSourceNodeNames.has(nodeName)
                      ? message.content
                      : event.kind === "content"
                        ? `${message.content ?? ""}${event.content}`
                        : message.content,
                  status: "streaming",
                }),
              ),
            };
          }

          if (event.event === "on_chat_model_start" || event.event === "on_chat_model_end") {
            return baseConversation;
          }

          if (event.event === "on_tool_start" || event.event === "tool_start") {
            return {
              ...baseConversation,
              messages: upsertNodeMessage(
                baseConversation.messages,
                {
                  nodeName: resolveNodeName(event),
                  nodeRunId: resolveNodeRunId(event),
                  userRound: event.user_round,
                  timestamp: event.timestamp,
                },
                (message) => ({
                  ...message,
                  state: "running",
                  tools: upsertNodeToolLog(message.tools, {
                    toolName: resolveToolName(event),
                    toolCallId: resolveToolCallId(event),
                    timestamp: event.timestamp,
                    input: resolveToolInput(event),
                    state: "running",
                  }),
                  status: "streaming",
                }),
              ),
            };
          }

          if (event.event === "on_tool_end" || event.event === "tool_end") {
            return {
              ...baseConversation,
              messages: upsertNodeMessage(
                baseConversation.messages,
                {
                  nodeName: resolveNodeName(event),
                  nodeRunId: resolveNodeRunId(event),
                  userRound: event.user_round,
                  timestamp: event.timestamp,
                },
                (message) => ({
                  ...message,
                  state: "running",
                  tools: upsertNodeToolLog(message.tools, {
                    toolName: resolveToolName(event),
                    toolCallId: resolveToolCallId(event),
                    timestamp: event.timestamp,
                    output: resolveToolOutput(event),
                    state: "done",
                  }),
                  status: "streaming",
                }),
              ),
            };
          }

          if (event.event === "error") {
            const errorMessage: ChatMessage = {
              id: createLocalMessageId("error"),
              kind: "error",
              message: event.message,
              errorType: event.error_type,
              createdAt: event.timestamp,
              status: "done",
            };

            return finalizeStreamingMessages({
              ...baseConversation,
              messages: [
                ...finalizeNodeMessages(baseConversation.messages, event.timestamp, "error"),
                errorMessage,
              ],
            });
          }

          if (event.event === "done") {
            const doneMessage: ChatMessage = {
              id: createLocalMessageId("event"),
              kind: "event",
              eventType: "done",
              title: "本轮回答已完成",
              description: "已接收完本次流式输出内容。",
              createdAt: event.timestamp,
              status: "done",
            };

            return finalizeStreamingMessages({
              ...baseConversation,
              messages: [...finalizeNodeMessages(baseConversation.messages, event.timestamp, "done"), doneMessage],
            });
          }

          return finalizeStreamingMessages(baseConversation);
        });

        return {
          ...currentState,
          conversations: sortConversations(nextConversations),
        };
      });
    };

    const requestWithTokenRefresh = async <T,>(requestFactory: (token: string) => Promise<T>) => {
      try {
        return await requestFactory(activeSession.tokens.access_token);
      } catch (error) {
        if (!(error instanceof ChatRequestError) || error.status !== 401) {
          throw error;
        }

        activeSession = await refreshAuthSession(activeSession);
        return requestFactory(activeSession.tokens.access_token);
      }
    };

    try {
      if (!activeConversation.initialized) {
        const initResult = await requestWithTokenRefresh((token) =>
          initializeConversation(token, {
            user_id: activeSession.user.id,
            conversation_id: activeConversation.id,
          }),
        );

        targetConversationId = initResult.conversation_id;
        activeStreamConversationRef.current = targetConversationId;

        setChatState((currentState) => {
          const nextConversations = currentState.conversations.map((conversation) => {
            if (conversation.id !== activeConversation.id) {
              return conversation;
            }

            return {
              ...conversation,
              id: initResult.conversation_id,
              initialized: true,
              updatedAt: new Date().toISOString(),
              isDraft: false,
            };
          });

          return {
            activeConversationId:
              currentState.activeConversationId === activeConversation.id
                ? initResult.conversation_id
                : currentState.activeConversationId,
            conversations: sortConversations(nextConversations),
          };
        });
      }

      await requestWithTokenRefresh((token) =>
        streamChatResponse({
          token,
          payload: {
            user_id: activeSession.user.id,
            conversation_id: targetConversationId,
            message: content,
            type: "run",
          },
          onEvent: applyEvent,
        }),
      );

      setChatState((currentState) => {
        const nextConversations = updateConversation(currentState.conversations, targetConversationId, (conversation) =>
          finalizeStreamingMessages(conversation),
        );

        return {
          ...currentState,
          conversations: sortConversations(nextConversations),
        };
      });
    } catch (error) {
      setChatState((currentState) => {
        const nextConversations = updateConversation(currentState.conversations, targetConversationId, (conversation) => {
          const errorMessage: ChatMessage = {
            id: createLocalMessageId("error"),
            kind: "error",
            message: error instanceof Error ? error.message : "聊天请求失败。",
            errorType: "RequestError",
            createdAt: new Date().toISOString(),
            status: "done",
          };

          return finalizeStreamingMessages({
            ...conversation,
            updatedAt: new Date().toISOString(),
            messages: [...conversation.messages, errorMessage],
          });
        });

        return {
          ...currentState,
          conversations: sortConversations(nextConversations),
        };
      });
    } finally {
      activeStreamConversationRef.current = null;
      setIsStreaming(false);
    }
  }, [activeConversation, draft, isStreaming]);

  return {
    activeConversation,
    conversations,
    historyConversations,
    createNewChat,
    deleteConversation,
    draft,
    hydrated,
    isStreaming,
    sendMessage,
    setActiveConversationId,
    setDraft,
  };
}
