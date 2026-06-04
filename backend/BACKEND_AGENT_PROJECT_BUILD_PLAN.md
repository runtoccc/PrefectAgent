# 智能体后端项目建设文档

## 1. 文档目标

这份文档站在“整个后端项目如何落地”的角度，统一规划以下内容：

- 后端项目首版要做哪些能力
- 各模块应该按什么顺序建设
- 工程级目录结构应该怎么组织
- 用户、认证、聊天、SSE、LangGraph、Redis、PostgreSQL 应该如何分层
- 首版哪些功能必须做，哪些功能可以后置

## 2. 项目目标与首版范围

当前后端项目的核心目标是提供一个可落地的智能体服务，满足以下主链路：

- 用户通过邮箱验证码完成注册
- 用户登录后拿到 JWT
- 前端携带 JWT 调用聊天接口
- 前端只上传本轮增量消息
- 后端基于 `conversation_id` 映射 `LangGraph thread_id`
- 后端通过 `LangGraph` 驱动模型和工具调用
- 后端内部通过 `astream_events` 持续读取文本和工具事件
- 聊天接口通过 `SSE` 持续返回归一化后的文本和工具事件
- 后端把完整结果写入审计存储，供展示和排障使用

首版建议只覆盖以下能力：

- 用户模型
- 待注册模型
- 注册发验证码
- 填写验证码完成注册
- 登录并签发 JWT
- 会话模型与审计消息模型
- `POST /api/v1/agent/chat`
- 稳定的 SSE 对外协议
- `LangGraph App + Checkpointer`
- `Redis` 全局任务数控制
- `asyncio` 单任务内部协程数量控制
- 结构化日志与 `trace_id`

## 3. 技术栈与职责划分

推荐首版技术栈如下：

- `FastAPI`：API 框架，负责路由、依赖注入、请求校验、异常处理
- `Pydantic`：请求体、响应体、SSE chunk 结构建模
- `PostgreSQL + SQLAlchemy`：用户、待注册记录、会话、审计消息、幂等结果等持久化
- `Redis`：全局任务槽位控制、必要的短期限流状态
- `JWT`：登录态签发与接口鉴权
- `LangGraph`：智能体执行编排
- `LangGraph Checkpointer / Store`：会话线程记忆存储
- `astream_events`：后端内部标准流式事件入口
- `asyncio`：超时、流式执行、单任务内部并发控制
- `Resend`：邮箱验证码发送服务
- `SSE`：面向前端的流式输出协议

职责边界建议保持清晰：

- `FastAPI` 不直接写业务细节
- `Service` 层不直接暴露 `LangGraph` 原生事件结构
- `LangGraph` 不直接感知路由层
- `Repository` 只负责数据读写
- `LangGraph` 记忆存储负责主状态恢复
- 审计消息表只负责展示、排障和分析，不负责主历史恢复

## 4. 工程级目录结构

推荐目录结构如下：

```text
backend/
  app/
    api/
      dependencies/
        auth.py
        request_context.py
      v1/
        auth.py
        agent.py
      router.py
    core/
      config.py
      exceptions.py
      logging.py
      responses.py
      security.py
    schemas/
      auth.py
      chat.py
      sse.py
    services/
      auth_service.py
      chat_service.py
      conversation_service.py
      email_service.py
      event_normalizer.py
    graphs/
      state.py
      server_layer.py
      memory.py
      tool_registry.py
    repositories/
      user_repository.py
      pending_registration_repository.py
      conversation_repository.py
      message_repository.py
      idempotency_repository.py
      task_slot_repository.py
    models/
      user.py
      auth.py
      conversation.py
      message.py
      command.py
    infra/
      db/
        base.py
        session.py
      cache/
        redis.py
      email/
        resend_client.py
      llm/
        model_client.py
      graph/
        checkpointer.py
        store.py
    main.py
```

## 5. 推荐模块边界

### 5.1 认证模块

负责：

- 用户注册
- 邮箱验证码发送
- 邮箱验证码校验
- 用户登录
- JWT 签发
- JWT 校验

### 5.2 会话模块

负责：

- 创建会话
- 查询会话归属
- 管理会话元信息
- 聚合会话审计视图

说明：

- 主上下文恢复不在这里做
- 真正的线程状态由 `LangGraph` 记忆负责

### 5.3 聊天模块

负责：

- 接收聊天请求
- 组装 `ChatCommand`
- 做幂等校验
- 调用 `LangGraph Server Layer`
- 消费 `astream_events`
- 归一化为 SSE
- 流结束后做审计落库

### 5.4 智能体模块

负责：

- 定义图状态
- 配置 checkpointer / store
- 触发模型调用
- 处理工具调用
- 输出 `astream_events`

### 5.5 基础设施模块

负责：

- PostgreSQL 连接池
- Redis 客户端
- Resend 客户端
- 模型客户端
- Graph memory 初始化
- 全局日志初始化

## 6. 核心数据模型

### 6.1 用户模型

```python
class UserModel(BaseModel):
    id: str
    username: str
    email: str
    password_hash: str
    is_active: bool
    email_verified: bool
    created_at: datetime
    updated_at: datetime
```

### 6.2 待注册模型

```python
class PendingRegistrationModel(BaseModel):
    id: str
    username: str
    email: str
    password_hash: str
    verification_code: str
    expires_at: datetime
    verified_at: datetime | None
    created_at: datetime
```

### 6.3 会话与审计消息模型

```python
class ConversationModel(BaseModel):
    id: str
    user_id: str
    title: str | None
    created_at: datetime
    updated_at: datetime


class MessageModel(BaseModel):
    id: str
    conversation_id: str
    turn_id: str
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    created_at: datetime
    metadata: dict[str, Any] | None = None
```

这里需要特别说明：

- `MessageModel` 用于后端内部审计消息建模和数据库持久化，不是前端请求体模型
- 前端请求仍然只需要上传本轮用户消息
- 主会话状态不从这张表恢复，而从 `LangGraph` 记忆恢复


### 6.4 聊天请求模型

```python
class ChatMessageInput(BaseModel):
    role: Literal["user"] = "user"
    content: str


class ChatRequest(BaseModel):
    conversation_id: UUID
    turn_id: UUID
    message: ChatMessageInput
```

### 6.5 内部命令对象

```python
@dataclass(slots=True)
class ChatCommand:
    user_id: str
    conversation_id: UUID
    turn_id: UUID
    input_message: ChatMessageInput
    trace_id: str
```

## 7. 首版 API 清单

首版建议先稳定这四个认证接口和一个聊天接口：

- `POST /api/v1/auth/register/send-code`
- `POST /api/v1/auth/register/complete`
- `POST /api/v1/auth/register/resend-code`
- `POST /api/v1/auth/login`
- `POST /api/v1/agent/chat`

聊天接口规则：

- 前端只上传本轮消息
- 后端自己把 `conversation_id` 映射为 `thread_id`
- 后端通过 `LangGraph` 记忆恢复线程状态
- 请求头必须带 `Authorization: Bearer <jwt>`
- 成功后返回 `text/event-stream`
- 流结束输出 `data: [DONE]`

## 8. SSE 协议约定

首版统一采用 `data: <json>` 结构，并通过 `object` 区分事件语义。

推荐保留以下几类 `object`：

- `message.delta`
- `message.error`
- `tool.calls`
- `tool.start`
- `tool.delta`
- `tool.result`
- `tool.error`

原则如下：

- 内部使用 `astream_events`
- 对前端输出稳定协议
- 不把 `LangGraph` 原生事件直接暴露给前端

## 9. LangGraph 集成原则

`LangGraph` 在整个项目中的定位不是路由层的一部分，而是聊天服务内部的智能体执行层。

建议关系如下：

```text
Browser
  -> Nginx
  -> Next.js
  -> FastAPI Route
      -> Auth Dependency
      -> Chat Service
          -> Conversation Repository
          -> Idempotency Repository
          -> LangGraph App + Checkpointer
              -> Model Client
              -> Tool Registry
```

`LangGraph Server Layer` 建议只暴露一个主入口：

- `async def astream_events(input_data: AgentGraphInput, config: RunnableConfig) -> AsyncIterator[dict]`

原则：

- `LangGraph Server Layer` 负责执行和记忆恢复
- 主聊天状态统一存放在 `LangGraph checkpointer / store`
- 业务数据库负责会话归属、幂等、审计消息和运维排障

## 10. Redis 与 asyncio 的边界

- `Redis` 负责控制系统同时执行中的总任务数
- `asyncio` 负责单个任务内部的协程并发控制

## 11. 日志与 trace_id

最小日志字段建议包含：

- `trace_id`
- `conversation_id`
- `turn_id`
- `user_id`
- `thread_id`
- `path`
- `status_code`
- `duration_ms`

## 12. 后端项目构建顺序

### 阶段 1：先搭工程骨架

先做：

- 创建工程级目录
- 初始化 `FastAPI` 项目
- 建立 `config`、`logging`、`exceptions`、`responses` 基础模块
- 建立统一的依赖提供者约定
- 接入 `PostgreSQL`
- 接入异步 `SQLAlchemy`
- 初始化 `Alembic`
- 接入 `Redis` 连接
- 接入 `Resend` 客户端
- 接入模型客户端

### 阶段 2：先做用户模型和认证基础

先做：

- `UserModel`
- `PendingRegistrationModel`
- `user_repository`
- `pending_registration_repository`
- 密码哈希能力
- `JWTBearer`
- `get_current_user`

### 阶段 3：做注册验证码链路

先做：

- `POST /api/v1/auth/register/send-code`
- `POST /api/v1/auth/register/complete`
- `POST /api/v1/auth/register/resend-code`
- `EmailService.send_verification_code`

### 阶段 4：做登录链路

先做：

- `POST /api/v1/auth/login`
- 用户状态校验
- `email_verified` 校验
- 返回 `TokenResponse`

### 阶段 5：做业务会话和审计消息存储

先做：

- `ConversationModel`
- `MessageModel`
- `conversation_repository`
- `message_repository`
- 会话归属校验
- 审计消息保存

完成标准：

- 可以校验某会话是否属于当前用户
- 可以保存 user / assistant / tool 审计消息
- 可以支持前端历史展示和排障查询

### 阶段 6：接入聊天接口外壳

先做：

- `POST /api/v1/agent/chat`
- `ChatRequest`
- `ChatCommand`
- `get_current_user`
- `StreamingResponse`
- SSE 基础输出函数
- 统一错误响应

### 阶段 7：接入 LangGraph Server Layer

先做：

- `GraphMessage`
- `AgentGraphInput`
- `server_layer.astream_events`
- `LangGraph checkpointer / store`
- `conversation_id -> thread_id` 约定
- 模型流式返回处理
- 工具调用事件归一化

完成标准：

- 可以从 graph memory 恢复线程状态
- 可以持续读取 `astream_events`
- 可以产出 `message.delta`
- 流结束后能拿到完整回复文本

### 阶段 8：接入工具调用事件

当普通文本流稳定后，再补工具调用事件给前端做动画。

### 阶段 9：补全幂等、并发、超时控制

先做：

- `turn_id` 幂等校验
- `idempotency_repository`
- `task_slot_repository`
- `Redis` 任务槽位
- `asyncio.timeout`
- `asyncio.Semaphore`

### 阶段 10：补日志、诊断和测试

先做：

- 统一结构化日志
- `trace_id` 贯穿全链路
- 全局异常映射
- 认证接口测试
- 聊天主链路测试
- Repository 层测试

## 13. 每个阶段的产出顺序总结

如果只看实施顺序，建议严格按下面的列表推进：

1. 工程骨架与配置
2. 用户模型
3. JWT 能力
4. 邮箱验证码注册
5. 登录接口
6. 业务会话与审计消息模型
7. 聊天接口外壳
8. SSE 协议稳定
9. LangGraph memory 与 `astream_events`
10. 工具调用事件
11. 幂等、Redis 任务槽位、超时控制
12. 日志与测试

## 14. 关键伪代码

```python
class ChatService:
    async def stream(self, command: ChatCommand):
        input_data = {
            "message": {
                "role": command.input_message.role,
                "content": command.input_message.content,
            }
        }
        config = {
            "configurable": {
                "thread_id": str(command.conversation_id),
                "user_id": command.user_id,
                "turn_id": str(command.turn_id),
                "trace_id": command.trace_id,
            }
        }

        async for event in self.graph_server.astream_events(input_data, config):
            chunk = self.event_normalizer.normalize(event, command)
            if chunk is not None:
                yield self.sse.encode(chunk)
```

## 15. 首版必须遵守的项目原则

- 前端只上传本轮增量消息，不上传完整历史
- 后端自己把 `conversation_id` 映射为 `thread_id`
- 主会话状态由 `LangGraph` 记忆恢复
- 聊天接口首版直接使用 SSE
- `Redis` 只负责系统同时执行中的任务数控制
- `asyncio` 只负责单任务内部协程并发控制
- 工具调用事件统一走稳定的 SSE 外层结构
- 鉴权失败使用标准 HTTP 状态码，不强行走 SSE
- 流建立后出错再通过 `message.error` 或 `tool.error` 返回

## 16. 结论

从项目建设顺序看，这个后端项目最合理的推进方式是：

1. 先把工程骨架搭好
2. 先把用户、注册、登录、JWT 做完
3. 再把业务会话和审计消息存储做好
4. 再把聊天 SSE 外壳跑通
5. 接入 `LangGraph` 记忆、`astream_events` 和工具调用事件
6. 最后补并发控制、日志完善和测试

从工程结构看，推荐采用“`api + schemas + services + graphs + repositories + infra + core`” 的分层方式，同时明确“`LangGraph` 记忆负责主状态，业务数据库负责审计与归属”。
