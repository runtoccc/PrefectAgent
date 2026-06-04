export type ChatStreamStatus = "streaming" | "done";

export type ChatNodeToolLog = {
  toolCallId: string | null;
  name: string | null;
  state: "running" | "done";
  input?: unknown;
  output?: unknown;
  createdAt: string;
};

export type ChatMessage =
  | {
      id: string;
      kind: "user" | "assistant" | "reasoning";
      content: string;
      createdAt: string;
      status?: ChatStreamStatus;
    }
  | {
      id: string;
      kind: "node";
      nodeName: string;
      nodeRunId: string;
      userRound?: number | null;
      state: "running" | "done" | "error";
      reasoning?: string | null;
      content?: string | null;
      summary?: unknown;
      tools: ChatNodeToolLog[];
      createdAt: string;
      endedAt?: string;
      status?: ChatStreamStatus;
    }
  | {
      id: string;
      kind: "compression";
      userRound?: number | null;
      state: "running" | "done";
      reason?: string | null;
      content?: string | null;
      createdAt: string;
      status?: ChatStreamStatus;
    }
  | {
      id: string;
      kind: "tool";
      name: string | null;
      toolCallId?: string | null;
      userRound?: number | null;
      state: "running" | "done";
      input: unknown;
      output?: unknown;
      createdAt: string;
      status?: ChatStreamStatus;
    }
  | {
      id: string;
      kind: "error";
      message: string;
      errorType?: string;
      createdAt: string;
      status?: ChatStreamStatus;
    }
  | {
      id: string;
      kind: "event";
      eventType: "done";
      title: string;
      description?: string;
      createdAt: string;
      status?: ChatStreamStatus;
    };

export type ChatConversation = {
  id: string;
  title: string;
  updatedAt: string;
  messages: ChatMessage[];
  initialized: boolean;
  lastUserRound: number | null;
  isDraft?: boolean;
};

export type ChatStorageState = {
  activeConversationId: string | null;
  conversations: ChatConversation[];
};

export type ConversationInitRequest = {
  user_id: string;
  conversation_id: string;
};

export type ConversationInitResponse = {
  conversation_id: string;
  user_id: string;
  message: string;
};

export type ChatAgentRequest = {
  user_id: string;
  conversation_id: string;
  message: string;
  type: "run";
};

export type ChatSseEventName =
  | "node_start"
  | "node_end"
  | "on_chat_model_start"
  | "on_chat_model_stream"
  | "on_chat_model_end"
  | "on_tool_start"
  | "on_tool_end"
  | "tool_start"
  | "tool_end"
  | "done"
  | "error";

export type ChatSseBaseEvent = {
  conversation_id: string;
  user_id: string;
  user_round: number;
  request_type: "run" | "retry" | "restart";
  event: ChatSseEventName;
  timestamp: string;
};

export type ChatModelStartEvent = ChatSseBaseEvent & {
  event: "on_chat_model_start";
  name?: string | null;
  model_name?: string | null;
  node_name?: string | null;
  node_run_id?: string | null;
  model_input?: unknown;
};

export type ChatModelStreamEvent = ChatSseBaseEvent & {
  event: "on_chat_model_stream";
  name?: string | null;
  model_name?: string | null;
  node_name?: string | null;
  node_run_id?: string | null;
  kind: "reasoning" | "content";
  content: string;
};

export type ChatModelEndEvent = ChatSseBaseEvent & {
  event: "on_chat_model_end";
  name?: string | null;
  model_name?: string | null;
  node_name?: string | null;
  node_run_id?: string | null;
  model_output?: unknown;
};

export type ChatToolStartEvent = ChatSseBaseEvent & {
  event: "on_tool_start" | "tool_start";
  name?: string | null;
  node_name?: string | null;
  node_run_id?: string | null;
  tool_name?: string | null;
  tool_call_id?: string | null;
  tool_input?: unknown;
  input?: unknown;
};

export type ChatToolEndEvent = ChatSseBaseEvent & {
  event: "on_tool_end" | "tool_end";
  name?: string | null;
  node_name?: string | null;
  node_run_id?: string | null;
  tool_name?: string | null;
  tool_call_id?: string | null;
  tool_output?: unknown;
  output?: unknown;
};

export type ChatDoneEvent = ChatSseBaseEvent & {
  event: "done";
};

export type ChatErrorEvent = ChatSseBaseEvent & {
  event: "error";
  message: string;
  error_type: string;
};

export type ChatNodeStartEvent = ChatSseBaseEvent & {
  event: "node_start";
  name?: string | null;
  node_name?: string | null;
  node_run_id?: string | null;
};

export type ChatNodeEndEvent = ChatSseBaseEvent & {
  event: "node_end";
  name?: string | null;
  node_name?: string | null;
  node_run_id?: string | null;
  node_output?: unknown;
};

export type ChatSseEvent =
  | ChatNodeStartEvent
  | ChatNodeEndEvent
  | ChatModelStartEvent
  | ChatModelStreamEvent
  | ChatModelEndEvent
  | ChatToolStartEvent
  | ChatToolEndEvent
  | ChatDoneEvent
  | ChatErrorEvent;
