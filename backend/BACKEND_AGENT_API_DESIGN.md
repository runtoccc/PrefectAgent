# 智能体后端 API 设计文档

## 1. 文档目标

本文档用于规划智能体后端的 API 技术路线，统一以下前提：

- 前端通过 `HTTP` 发送本轮增量消息
- 请求头中携带 `JWT`
- 请求体中携带 `conversation_id`、`turn_id` 和本轮用户消息
- 后端使用 `FastAPI`
- 后端使用 `LangGraph` 进行智能体编排
- 后端使用 `LangGraph` 的记忆存储机制作为主会话状态来源
- 后端内部通过 `graph.astream_events(...)` 读取事件流
- 后端对前端输出稳定的 SSE 协议，而不是直接透传 `LangGraph` 原生事件

本文档重点解决以下问题：

- API 层如何接收和校验 `header + body`
- JWT 如何校验和注入用户上下文
- 请求数据如何建模
- `LangGraph` 记忆存储如何与 API 层解耦
- `astream_events` 如何驱动后端 SSE 输出
- 前端协议如何与框架内部事件解耦

## 2. 设计原则

### 2.1 后端鉴权

本方案明确采用后端鉴权模式：

- 用户身份只信任 `JWT`
- `JWT` 统一通过 `Authorization: Bearer <jwt>` 传递
- 会话归属、工具权限、模型权限在后端完成
- 不信任 body 中任何用户标识

### 2.2 分层解耦

- `API 层`：处理协议、鉴权依赖、请求响应格式
- `Schema 层`：处理请求和响应模型校验
- `Service 层`：处理业务规则、幂等、事件归一化和调用编排
- `Graph 层`：封装 `LangGraph` 图、记忆、工具和事件流
- `Repository 层`：封装会话、审计消息、幂等记录等持久化逻辑

### 2.3 首版状态恢复策略

首版明确采用 `LangGraph` 记忆存储机制作为主状态来源，而不是业务消息表增量恢复。

- 前端每次只上传本轮增量消息
- 后端将 `conversation_id` 映射为 `thread_id`
- `LangGraph checkpointer / store` 负责恢复该线程下的上下文状态
- 业务 `messages` 表如保留，仅用于审计、展示、检索和排障

### 2.4 首版流式策略

首版直接采用 SSE，不再先做非流式版本。

- 后端内部消费 `astream_events`
- 后端将内部事件归一化成稳定 SSE chunk
- 前端只依赖外部协议，不依赖 `LangGraph` 事件字段

## 3. 总体架构

### 3.1 请求链路

1. 前端发起 `POST /api/v1/agent/chat`
2. 请求头携带 `Authorization: Bearer <jwt>`
3. 请求体携带 `conversation_id`、`turn_id`、`message`
4. `FastAPI` 路由接收请求
5. `JWT` 依赖组件完成鉴权
6. `Pydantic` 模型完成协议校验
7. `Service` 层完成业务校验和 graph 输入组装
8. `Service` 层通过 `configurable.thread_id = str(conversation_id)` 调用 `LangGraph`
9. `LangGraph` 从记忆存储恢复线程状态并执行图
10. `Service` 层消费 `astream_events` 并转换为 SSE chunk
11. API 层返回统一 SSE 响应

### 3.2 模块职责

#### FastAPI

- 接收请求
- 注入鉴权用户
- 触发数据校验
- 统一异常映射
- 输出标准 SSE 或标准错误 JSON

#### Service 层

- 校验会话是否存在
- 校验会话是否属于当前用户
- 校验 `turn_id` 是否重复
- 组装 `LangGraph` 输入和配置
- 消费 `astream_events`
- 将内部事件归一化为稳定的 SSE chunk
- 保存审计消息和执行结果

#### LangGraph 层

- 维护智能体执行图
- 配置记忆存储和检查点机制
- 调用模型和工具
- 通过 `astream_events` 输出运行事件

#### Repository 层

- 持久化会话元数据
- 持久化审计消息或最终结果
- 幂等控制
- 记录 trace 与审计日志

## 4. 接口设计

### 4.1 路由定义

首版只保留一个最小必需接口：

- `POST /api/v1/agent/chat`

说明：

- 前端只发送本轮增量消息
- 主上下文由 `LangGraph` 记忆存储恢复
- `conversation_id` 作为业务会话 ID，同时映射为 graph 线程 ID

核心聊天接口如下：

```http
POST /api/v1/agent/chat
Authorization: Bearer <jwt>
Content-Type: application/json
Accept: text/event-stream
```

### 4.2 请求体设计

建议首版 body 使用如下结构：

```json
{
  "conversation_id": "2a7d4fe8-2458-4d84-a0af-c768efbb4d1a",
  "turn_id": "889dc5f8-f95b-42f6-8de8-5730ff8994d0",
  "message": {
    "role": "user",
    "content": "帮我总结一下这份文档"
  }
}
```

字段说明：

- `conversation_id`：当前业务会话 ID，同时映射到 `LangGraph thread_id`
- `turn_id`：当前单轮请求 ID，用于幂等和追踪
- `message.role`：消息角色，首版固定为 `user`
- `message.content`：本轮新增用户输入文本

请求约束：

- 前端只上传本轮增量消息
- 前端不上传完整 `history`
- 前端不回传 graph 状态
- 后端基于 `conversation_id` 恢复 `LangGraph` 线程记忆

### 4.3 SSE 响应设计

首版建议 `POST /api/v1/agent/chat` 直接返回 `text/event-stream`，并采用“稳定前端协议 + 后端事件归一化”的策略。

推荐的 `object` 取值如下：

- `message.delta`
- `message.error`
- `tool.calls`
- `tool.start`
- `tool.delta`
- `tool.result`
- `tool.error`

`astream_events` 与 SSE 的映射建议如下：

- `on_chat_model_stream` 或等价文本事件，映射为 `message.delta`
- `on_tool_start`，映射为 `tool.start`
- `on_tool_stream` 或工具过程事件，映射为 `tool.delta`
- `on_tool_end`，映射为 `tool.result`
- 模型或工具异常事件，映射为 `message.error` 或 `tool.error`

示例：

```text
data: {"id":"run_001","object":"tool.start","created":1778841763,"model":"agent-v1","conversation_id":"2a7d4fe8-2458-4d84-a0af-c768efbb4d1a","turn_id":"889dc5f8-f95b-42f6-8de8-5730ff8994d0","choices":[{"index":0,"delta":{"tool_call_id":"call_001","tool_name":"search_web","status":"running"}}]}

data: {"id":"run_001","object":"message.delta","created":1778841766,"model":"agent-v1","conversation_id":"2a7d4fe8-2458-4d84-a0af-c768efbb4d1a","turn_id":"889dc5f8-f95b-42f6-8de8-5730ff8994d0","choices":[{"index":0,"delta":{"content":"北京今天天气晴朗，气温约 28℃。"}}]}

data: [DONE]
```

### 4.4 错误响应设计

流建立前的错误直接返回普通 HTTP JSON：

```json
{
  "code": "ERROR_CODE",
  "message": "human readable message",
  "details": {},
  "trace_id": "trace_01jv2m0h2f0s4x3d5z8n7q1m1r"
}
```

流建立后的错误：

- 模型生成错误：返回 `object = "message.error"`
- 工具执行错误：返回 `object = "tool.error"`

## 5. 数据模型设计

### 5.1 Pydantic 请求模型

```python
class ChatMessageInput(BaseModel):
    role: Literal["user"] = "user"
    content: str


class ChatRequest(BaseModel):
    conversation_id: UUID
    turn_id: UUID
    message: ChatMessageInput
```

### 5.2 审计消息模型

如果项目仍需要保存完整消息记录，建议把 `messages` 表定位为审计与展示用途，而不是 `LangGraph` 会话恢复的主来源。

```python
class MessageModel(BaseModel):
    id: str
    conversation_id: UUID
    turn_id: UUID
    role: Literal["user", "assistant", "tool", "system"]
    content: str
    created_at: datetime
    metadata: dict[str, Any] | None = None
```


### 5.3 SSE Chunk 模型

```python
class BaseChunk(BaseModel):
    id: str
    object: str
    created: int
    model: str
    conversation_id: str
    turn_id: str
```

建议继续细分：

- `MessageDeltaChunk`
- `MessageErrorChunk`
- `ToolCallsChunk`
- `ToolStartChunk`
- `ToolDeltaChunk`
- `ToolResultChunk`
- `ToolErrorChunk`

### 5.4 内部命令对象

```python
@dataclass(slots=True)
class ChatCommand:
    user_id: str
    conversation_id: UUID
    turn_id: UUID
    input_message: ChatMessageInput
    trace_id: str
```

### 5.5 Graph 输入与配置模型

建议图输入只包含当前轮用户输入，历史状态通过 `LangGraph` 记忆自动恢复。

```python
class GraphMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str


class AgentGraphInput(TypedDict):
    message: GraphMessage
```

推荐 `configurable` 中至少包含：

- `thread_id`

说明：

- `thread_id` 是 `LangGraph` 记忆恢复所需的最小关键字段
- `user_id`、`turn_id`、`trace_id` 建议保留在业务层、日志层和幂等层处理
- 不建议为了记忆恢复把所有业务 ID 都塞进 `LangGraph configurable`

## 6. 业务校验与幂等

### 6.1 业务校验

业务校验由 `Service` 层完成，校验内容包括：

- `conversation_id` 是否存在
- 当前会话是否属于当前 `user_id`
- `turn_id` 是否已经被处理
- 当前线程的 `LangGraph` 状态是否可继续执行
- 用户是否有权限访问指定模型和工具

### 6.2 幂等策略

建议把 `turn_id` 作为幂等键。

- 若 `turn_id` 首次出现，则正常处理
- 若 `turn_id` 已存在且已成功落库，则直接返回已处理结果或重放 SSE
- 若 `turn_id` 正在处理中，可返回 `409`
- 若用户主动点击 `stop` 后再次发送，必须生成新的 `turn_id`

## 7. LangGraph 集成设计

### 7.1 图层定位

- API 层只负责接收请求、鉴权、参数校验、并发控制和流式返回
- `LangGraph` 不直接暴露给路由层，而是封装在 `Service` 层内部
- `LangGraph` 记忆存储负责恢复线程状态
- `Service` 层负责把当前用户输入和最小 graph 配置整理后交给 `LangGraph`
- `Service` 层负责消费 `astream_events` 并映射为稳定 SSE 协议

### 7.2 Graph 输出约定

建议保留如下主入口：

- `async def astream_events(input: AgentGraphInput, config: RunnableConfig) -> AsyncIterator[dict]`

如果项目想对外隐藏框架细节，也可以在 server layer 中提供一个薄包装器：

- `async def stream_events(command: ChatCommand) -> AsyncIterator[dict]`

但其内部仍应调用 `graph.astream_events(..., version="v2")`。

### 7.3 事件归一化策略

后端不建议把 `astream_events` 的原生字段直接透传给前端。

建议增加一个事件归一化层，负责：

- 识别事件类型，例如模型流、工具开始、工具结束、图错误
- 提取必要字段，例如文本增量、工具名、参数、结果摘要
- 补充 `conversation_id`、`turn_id`、`trace_id`
- 生成稳定的 SSE chunk JSON

这里要注意：

- 这些字段是对前端协议、日志和排障有用的业务字段
- 它们不要求作为 `LangGraph` 记忆恢复参数传入 `configurable`

简化伪代码如下：

```python
async for event in graph.astream_events(input_data, config=config, version="v2"):
    chunk = normalize_langgraph_event(event, command)
    if chunk is not None:
        yield chunk
```

## 8. asyncio 与并发控制

### 8.1 异步函数边界

推荐以下模块使用 `async def`：

- FastAPI 路由
- Service 主流程
- LangGraph Server Layer
- Repository 数据访问
- 模型调用
- 工具调用
- `LangGraph astream_events` 消费流程

### 8.2 超时控制

```python
import asyncio


async with asyncio.timeout(60):
    async for event in graph.astream_events(input_data, config=config, version="v2"):
        yield event
```

### 8.3 并发控制

当前方案建议把并发控制分成两层：

- 第一层：使用 `Redis` 控制系统同时执行中的任务总数
- 第二层：使用 `asyncio` 控制单个任务内部同时执行的协程数量

## 9. API 层处理流程

`POST /api/v1/agent/chat` 的标准处理步骤如下：

1. 生成或读取 `trace_id`
2. 鉴权依赖解析 JWT
3. `Pydantic` 校验 body
4. 校验会话归属
5. 校验 `turn_id` 幂等
6. 申请 `Redis` 任务槽位
7. 组装 `ChatCommand`
8. 计算 `thread_id = str(conversation_id)`
9. `ChatService` 调用 `LangGraph astream_events`
10. 后端按事件逐步写入 SSE
11. 可选地保存本轮 user / assistant / tool 审计消息
12. 释放任务槽位并返回 `data: [DONE]`

## 10. 日志与可观测性

建议日志至少包含以下字段：

- `trace_id`
- `conversation_id`
- `turn_id`
- `user_id`
- `thread_id`
- `status_code`
- `duration_ms`

## 11. 推荐目录结构

```text
app/
  api/
    v1/
      routes/
        auth.py
        agent.py
  core/
    config.py
    security.py
    exceptions.py
    logging.py
  infra/
    db/
      base.py
      session.py
    graph/
      checkpointer.py
      store.py
  schemas/
    auth.py
    chat.py
    sse.py
  services/
    auth_service.py
    chat_service.py
    event_normalizer.py
  graphs/
    agent_graph.py
    server_layer.py
    memory.py
    tool_registry.py
  repositories/
    conversation_repository.py
    message_repository.py
    idempotency_repository.py
    task_slot_repository.py
    user_repository.py
  models/
    auth.py
    command.py
    user.py
  main.py
```

## 12. 参考伪代码

### 12.1 Route 层

```python
@router.post("/agent/chat")
async def chat(
    request: Request,
    body: ChatRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
):
    trace_id = get_or_create_trace_id(request)
    command = ChatCommand(
        user_id=current_user.user_id,
        conversation_id=body.conversation_id,
        turn_id=body.turn_id,
        input_message=body.message,
        trace_id=trace_id,
    )
    return StreamingResponse(
        chat_service.stream(command),
        media_type="text/event-stream",
    )
```

### 12.2 Service 层

```python
class ChatService:
    async def stream(self, command: ChatCommand):
        config = {
            "configurable": {
                "thread_id": str(command.conversation_id),
            }
        }
        graph_input = {
            "message": {
                "role": command.input_message.role,
                "content": command.input_message.content,
            }
        }

        async for event in self.graph_server.astream_events(graph_input, config):
            chunk = self.event_normalizer.normalize(event, command)
            if chunk is not None:
                yield self.sse.encode(chunk)
```

说明：

- 这里传给 `LangGraph` 的最小配置只需要 `thread_id`
- `command.user_id`、`command.turn_id`、`command.trace_id` 仍然保留在业务层，供会话归属校验、幂等控制、日志追踪和 SSE 归一化使用

## 13. 第一阶段最小可交付

建议第一阶段只完成以下能力：

- `POST /api/v1/agent/chat`
- JWT 鉴权
- 请求体字段校验
- 会话归属校验
- `turn_id` 幂等控制
- `Redis` 全局任务数控制
- `LangGraph checkpointer / store`
- `LangGraph` 单轮调用
- `astream_events` 消费与 SSE 归一化
- 基础日志与 `trace_id`

## 14. 关键结论

这套后端设计的核心是：

- `FastAPI` 负责 API 协议、依赖注入和异常映射
- `Service` 负责会话归属、幂等、事件归一化与业务编排
- `LangGraph` 负责智能体执行流程和记忆恢复
- `astream_events` 负责产出内部流式事件
- SSE 归一化层负责对前端输出稳定协议

在当前方案下，前端只负责上传本轮会话增量，后端基于 `conversation_id -> thread_id` 自动恢复 `LangGraph` 线程状态，再驱动智能体继续执行。
