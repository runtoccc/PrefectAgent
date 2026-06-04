# 前端构建方案：SSE 聊天 + 工具调用可视化

## 1. 目标

构建一个前后端分离的聊天前端页面，满足以下要求：

- 浏览器不直接请求 `FastAPI`
- 请求链路为：`Browser -> Nginx -> Next.js route.ts -> FastAPI`
- `FastAPI` 通过 `SSE` 返回结构化事件流
- 返回内容包含：
  - assistant 文本增量
  - 工具调用开始
  - 工具调用中状态
  - 工具调用结果
  - 工具调用错误
- 前端需要像 `LobeChat` / `NextChat` 一样渲染：
  - 聊天消息
  - 工具调用中的动画
  - 工具结果卡片

## 2. 推荐链路

### 2.1 请求链路

1. 用户在前端输入消息并点击发送
2. 浏览器向 `Nginx` 发起请求
3. `Nginx` 将请求转发到 `Next.js`
4. `Next.js` 的 `app/api/chat/route.ts` 接收请求
5. `route.ts` 将请求转发到本机 `FastAPI`
6. `FastAPI` 通过 `SSE` 返回结构化事件流
7. `route.ts` 原样透传事件流给浏览器
8. 前端逐条解析事件并更新 UI

### 2.2 各层职责

#### Nginx

- 仅做反向代理
- 不处理业务数据
- 不处理工具调用逻辑

#### Next.js route.ts

- 作为 BFF / 代理层
- 隐藏真实后端地址
- 透传用户 JWT 与用户配置
- 不在前端完成 API Key 校验
- 不在 `route.ts` 做业务鉴权判断
- 透传 `SSE`
- 可选：做兜底错误转换

#### FastAPI

- 完成所有鉴权与权限判断
- 读取请求中的 JWT
- 根据 JWT 解析用户身份与权限
- 模型调用
- 工具调用
- MCP 编排
- 向前端输出结构化 `SSE`

#### 前端页面

- 管理聊天状态
- 解析 `SSE`
- 渲染消息
- 渲染工具调用卡片
- 显示调用中动画
- 不校验用户 API Key 是否有效
- 不承担业务鉴权逻辑
- 发起请求时携带 JWT

## 2.3 鉴权原则

本方案明确采用后端鉴权模式：

- 所有鉴权在 `FastAPI` 完成
- 前端不校验 Token、模型权限、工具权限
- 前端仅负责收集用户输入，并透传给后端
- 用户身份通过 JWT 传递
- `Next.js route.ts` 只做透传和必要封装，不做真正的权限判断

### 2.3.1 推荐做法

- 浏览器请求发到 `Next.js route.ts`
- 浏览器在请求头中携带 JWT
- `route.ts` 将 JWT 继续转发给 `FastAPI`
- `FastAPI` 决定：
  - 用户是否有权访问
  - 使用哪个模型
  - 是否允许调用某些工具
  - 是否允许访问某个 MCP server

### 2.3.2 JWT 传递方式

推荐统一使用标准 `Authorization` 头：

```http
Authorization: Bearer <jwt>
```

说明：

- JWT 由前端在发起请求时附带
- `Next.js route.ts` 原样透传给 `FastAPI`
- `FastAPI` 负责校验签名、解析用户身份、判断权限
- `SSE` 事件流中不返回 JWT

### 2.3.3 前端边界

前端可以做：

- 输入校验
- 必填项检查
- 空消息拦截
- loading 状态
- 错误提示展示

前端不做：

- JWT 真伪校验
- 账户权限校验
- 工具权限校验
- MCP 权限校验
- 模型可用性判定

## 3. 页面最小结构

推荐做一个最小聊天页，避免一开始接入复杂项目结构。

### 3.1 页面组成

- 顶部栏
  - 标题
  - 后端状态标签
- 消息区
  - 用户消息
  - assistant 消息
  - 工具调用卡片
- 底部输入区
  - 输入框
  - 发送按钮
  - 停止按钮
  - 清空按钮

### 3.2 推荐文件结构

```text
app/
  chat/
    page.tsx
  api/
    chat/
      route.ts

components/
  chat/
    MessageList.tsx
    MessageItem.tsx
    ToolCallCard.tsx
    Composer.tsx

lib/
  chat/
    types.ts
    sse-parser.ts
    reducer.ts
```

## 4. 前端统一数据模型

前端不要直接依赖后端原始响应结构，建议先映射成统一状态模型。

```ts
export type ChatRole = 'user' | 'assistant' | 'system' | 'tool';

export type ToolStatus =
  | 'pending'
  | 'running'
  | 'success'
  | 'error'
  | 'cancelled';

export interface ChatSession {
  sessionId: string;
  title?: string;
  createdAt: string;
  updatedAt: string;
}

export interface UserMessage {
  id: string;
  type: 'message';
  role: 'user';
  content: string;
  createdAt: string;
  status?: 'sent' | 'failed';
}

export interface AssistantMessage {
  id: string;
  type: 'message';
  role: 'assistant';
  content: string;
  createdAt: string;
  status: 'streaming' | 'done' | 'error';
  model?: string;
  traceId?: string;
}

export interface ToolCallItem {
  id: string;
  type: 'tool';
  toolName: string;
  displayName: string;
  status: ToolStatus;
  createdAt: string;
  updatedAt: string;
  icon?: string;
  summary?: string;
  args?: Record<string, unknown>;
  result?: unknown;
  resultText?: string;
  error?: {
    code?: string;
    message: string;
    retryable?: boolean;
  };
  timing?: {
    startedAt?: string;
    finishedAt?: string;
    durationMs?: number;
  };
  meta?: {
    server?: string;
    mcpServer?: string;
    source?: 'mcp' | 'builtin' | 'http' | 'custom';
  };
}

export type ChatItem = UserMessage | AssistantMessage | ToolCallItem;
```

## 5. SSE 协议设计

为了方便前端渲染，建议后端返回自定义但结构稳定的事件流。

### 5.1 统一包络

```ts
export interface SSEEnvelope<T = unknown> {
  version: '1.0';
  requestId: string;
  sessionId: string;
  messageId?: string;
  eventId: string;
  seq: number;
  type: string;
  timestamp: string;
  data: T;
}
```

### 5.2 事件类型

建议定义以下事件：

- `conversation.start`
- `message.start`
- `message.delta`
- `message.end`
- `tool.start`
- `tool.delta`
- `tool.result`
- `tool.error`
- `message.error`
- `conversation.error`
- `conversation.end`
- `ping`

## 6. 所有事件字段定义

### 6.1 conversation.start

表示本轮响应开始。

```ts
export interface ConversationStartData {
  title?: string;
  model?: string;
  capabilities?: {
    tools?: boolean;
    mcp?: boolean;
    vision?: boolean;
  };
}
```

### 6.2 message.start

表示 assistant 消息开始。

```ts
export interface MessageStartData {
  messageId: string;
  role: 'assistant';
  model?: string;
  parentMessageId?: string;
}
```

### 6.3 message.delta

表示 assistant 文本增量。

```ts
export interface MessageDeltaData {
  messageId: string;
  delta: string;
}
```

### 6.4 message.end

表示 assistant 消息结束。

```ts
export interface MessageEndData {
  messageId: string;
  finishReason: 'stop' | 'tool_calls' | 'error' | 'cancelled';
  usage?: {
    promptTokens?: number;
    completionTokens?: number;
    totalTokens?: number;
  };
}
```

### 6.5 tool.start

表示工具开始调用，前端据此显示“调用中”卡片。

```ts
export interface ToolStartData {
  toolCallId: string;
  messageId: string;
  toolName: string;
  displayName: string;
  icon?: string;
  summary?: string;
  args?: Record<string, unknown>;
  meta?: {
    source?: 'mcp' | 'builtin' | 'http' | 'custom';
    mcpServer?: string;
    server?: string;
  };
}
```

### 6.6 tool.delta

表示工具调用过程中的增量状态。

```ts
export interface ToolDeltaData {
  toolCallId: string;
  phase?: 'preparing' | 'running' | 'postprocessing';
  summary?: string;
  progressText?: string;
  progressPercent?: number;
}
```

### 6.7 tool.result

表示工具成功返回。

```ts
export interface ToolResultData {
  toolCallId: string;
  status: 'success';
  result: unknown;
  resultText?: string;
  summary?: string;
  timing?: {
    durationMs?: number;
  };
}
```

### 6.8 tool.error

表示工具调用失败。

```ts
export interface ToolErrorData {
  toolCallId: string;
  status: 'error';
  error: {
    code?: string;
    message: string;
    retryable?: boolean;
  };
  timing?: {
    durationMs?: number;
  };
}
```

### 6.9 message.error

表示当前 assistant 消息失败。

```ts
export interface MessageErrorData {
  messageId?: string;
  error: {
    code?: string;
    message: string;
    retryable?: boolean;
  };
}
```

### 6.10 conversation.error

表示整轮会话失败。

```ts
export interface ConversationErrorData {
  error: {
    code?: string;
    message: string;
    retryable?: boolean;
  };
}
```

### 6.11 conversation.end

表示整轮响应结束。

```ts
export interface ConversationEndData {
  status: 'done' | 'error' | 'cancelled';
}
```

## 7. SSE 返回示例

```text
event: message.start
data: {"version":"1.0","requestId":"req_001","sessionId":"sess_001","messageId":"msg_001","eventId":"evt_001","seq":1,"type":"message.start","timestamp":"2026-05-15T10:00:00.000Z","data":{"messageId":"msg_001","role":"assistant","model":"deepseek-chat"}}

event: tool.start
data: {"version":"1.0","requestId":"req_001","sessionId":"sess_001","messageId":"msg_001","eventId":"evt_002","seq":2,"type":"tool.start","timestamp":"2026-05-15T10:00:01.000Z","data":{"toolCallId":"tool_001","messageId":"msg_001","toolName":"search_web","displayName":"网络搜索","summary":"正在搜索：北京天气","args":{"query":"北京天气"},"meta":{"source":"mcp","mcpServer":"search-server"}}}

event: tool.result
data: {"version":"1.0","requestId":"req_001","sessionId":"sess_001","messageId":"msg_001","eventId":"evt_003","seq":3,"type":"tool.result","timestamp":"2026-05-15T10:00:02.000Z","data":{"toolCallId":"tool_001","status":"success","summary":"已找到 3 条结果","result":{"items":[{"title":"北京天气","snippet":"今天晴 28℃"}]}}}

event: message.delta
data: {"version":"1.0","requestId":"req_001","sessionId":"sess_001","messageId":"msg_001","eventId":"evt_004","seq":4,"type":"message.delta","timestamp":"2026-05-15T10:00:03.000Z","data":{"messageId":"msg_001","delta":"根据搜索结果，北京今天晴，28℃。"}}

event: message.end
data: {"version":"1.0","requestId":"req_001","sessionId":"sess_001","messageId":"msg_001","eventId":"evt_005","seq":5,"type":"message.end","timestamp":"2026-05-15T10:00:04.000Z","data":{"messageId":"msg_001","finishReason":"stop"}}

event: conversation.end
data: {"version":"1.0","requestId":"req_001","sessionId":"sess_001","eventId":"evt_006","seq":6,"type":"conversation.end","timestamp":"2026-05-15T10:00:04.100Z","data":{"status":"done"}}
```

## 8. 前端状态管理建议

最小版本可以使用 `useReducer`，不必一开始上复杂状态库。

```ts
interface ChatState {
  session: ChatSession | null;
  items: ChatItem[];
  loading: boolean;
  error?: string;
  requestId?: string;
}
```

建议支持以下 action：

- `ADD_USER_MESSAGE`
- `START_ASSISTANT_MESSAGE`
- `APPEND_ASSISTANT_DELTA`
- `START_TOOL_CALL`
- `UPDATE_TOOL_CALL`
- `FINISH_TOOL_CALL`
- `FAIL_TOOL_CALL`
- `FINISH_ASSISTANT_MESSAGE`
- `SET_ERROR`
- `RESET_CHAT`

## 9. 前端渲染规则

### 9.1 用户消息

- 右侧气泡
- 纯文本或 Markdown

### 9.2 assistant 消息

- 左侧气泡
- 支持流式追加
- 流式状态下显示闪烁光标

### 9.3 工具调用卡片

每个工具调用单独渲染为卡片，显示：

- 工具图标
- 工具名称
- 当前状态
- 调用摘要
- 参数预览
- 结果预览
- 错误信息

## 10. 工具调用动画建议

### 10.1 运行中

- 卡片淡入
- 图标旋转
- 标题后显示三个脉冲点
- 左侧边框高亮

### 10.2 成功

- 旋转图标切换为勾选
- 结果区域展开

### 10.3 失败

- 卡片边框变红
- 展示错误文案

## 11. 前端请求体建议

前端发给 `route.ts` 的 body 建议统一如下。

说明：

- 本方案默认不在 `body` 中传递 JWT
- JWT 建议统一放在 `Authorization` 请求头
- 前端只负责透传，不负责校验
- 真正的鉴权和合法性检查由 `FastAPI` 完成

```ts
export interface ChatRequestBody {
  sessionId: string;
  message: string;
  history?: Array<{
    role: 'user' | 'assistant' | 'tool' | 'system';
    content: string;
  }>;
  options?: {
    stream?: boolean;
    model?: string;
    temperature?: number;
  };
  metadata?: {
    client: 'web';
    locale?: string;
  };
}
```

### 11.1 Header 透传建议

推荐使用标准认证头：

```http
Authorization: Bearer <jwt>
```

辅助请求头可保留：

```text
x-session-id
```

### 11.2 Body 与 Header 的使用建议

- JWT 放在 `Authorization` 头
- 业务参数放在 `body`
- 不建议把 JWT 放在 `body`

## 12. route.ts 设计建议

`Next.js route.ts` 的职责：

- 接收前端请求
- 做基础 body 校验
- 读取并透传 `Authorization` 头
- 转发到 `FastAPI`
- 透传 `text/event-stream`
- 统一异常处理

注意：

- `route.ts` 不负责判断 JWT 是否有效
- `route.ts` 不负责判断用户是否有权调用工具
- `route.ts` 仅做网关层封装

### 12.1 route.ts 请求头透传规则

建议至少透传以下头：

```text
Authorization
Content-Type
x-session-id
```

### 12.2 SSE 返回约束

SSE 返回内容只包含业务事件，不包含以下敏感信息：

- JWT
- Refresh Token
- 用户明文 API Key
- 服务端内部密钥

建议前端请求：

```text
/api/chat
```

建议 `route.ts` 转发到：

```text
http://127.0.0.1:8000/api/chat/stream
```

## 13. 错误处理策略

### 13.1 会话级错误

如：

- 网络失败
- 后端 500
- 模型调用失败

前端行为：

- 停止 loading
- 显示 toast
- 标记当前 assistant 消息失败

### 13.2 工具级错误

如：

- 工具参数错误
- 工具调用超时
- MCP server 不可用

前端行为：

- 仅将对应工具卡片标记为失败
- assistant 消息可继续生成

## 14. MCP 映射建议

后端内部可以使用 `MCP`，但发给前端时建议统一映射为工具生命周期事件。

映射规则建议：

- MCP server name -> `meta.mcpServer`
- MCP tool name -> `toolName`
- MCP 参数 -> `args`
- MCP 返回值 -> `result`
- MCP 执行状态 -> `tool.start` / `tool.result` / `tool.error`

前端不直接识别原生 `MCP` 协议，而是只识别统一工具事件。

## 15. 第一阶段最小可交付内容

建议先实现：

- 单页面聊天
- 文本流式渲染
- 单工具调用卡片
- 多工具顺序展示
- 工具结果展示
- 错误态展示
- 停止生成

暂时不做：

- 多会话管理
- 登录注册
- 模型管理
- 历史记录持久化
- 复杂插件生态

## 16. 实施顺序

1. 先定义好 SSE 协议
2. 让 `FastAPI` 返回假数据流
3. 前端实现完整渲染
4. 再接真实模型调用
5. 再接真实工具和 MCP
6. 最后美化成正式风格

## 17. 关键结论

这套方案的核心目标不是完全兼容 OpenAI，而是让前端稳定识别并渲染：

- assistant 文本流
- 工具开始调用
- 工具运行中
- 工具返回结果
- 工具失败

最关键字段是：

- `type`
- `requestId`
- `sessionId`
- `messageId`
- `toolCallId`
- `seq`
- `status`
- `summary`
- `result`
