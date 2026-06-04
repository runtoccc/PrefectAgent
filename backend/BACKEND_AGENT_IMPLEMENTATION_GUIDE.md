# 智能体后端落地实施文档

## 1. 文档目标

这份文档不是再重复讨论架构原则，而是把“现在应该如何一步一步写代码”说清楚，方便直接落地开发。

本文档重点回答四个问题：

- 整个后端项目的推荐文件目录是什么
- 第一版到底先写哪些文件
- 整个项目应该按什么顺序构建
- 第一版应该提供哪些 API，哪些内容可以先不做

当前文档默认采用以下约定：

- 后端使用 `FastAPI`
- 数据库使用 `PostgreSQL + SQLAlchemy`
- 数据访问使用异步 `AsyncSession`
- 前端只上传本轮增量消息
- 后端使用 `LangGraph` 记忆存储机制作为主会话状态来源
- 后端内部通过 `astream_events` 读取图执行事件
- 后端通过 `SSE` 向前端返回归一化后的流式结果

## 2. 第一版最终目标

第一版的目标不是做一个功能齐全的平台，而是先把一条最小主链路跑通：

1. 用户可以注册并登录
2. 前端可以拿着 JWT 调用聊天接口
3. 前端只上传本轮用户消息
4. 后端把 `conversation_id` 映射为 `LangGraph thread_id`
5. 后端调用带记忆存储的 `LangGraph`
6. 后端通过 `astream_events` 消费内部事件
7. 后端通过 `SSE` 返回前端稳定协议
8. 流结束后把本轮审计消息增量写入数据库

只要这条主链路稳定，后续再补：

- 工具调用事件细化
- 幂等重放
- 全局并发控制
- 更复杂的图节点
- 停止生成

## 3. 推荐目录结构

推荐采用如下结构：

```text
backend/
    main.py
    core/
      config.py
      exceptions.py
      logging.py
      security.py
    infra/
      db.py
      redis.py
      resend.py
      model_client.py
      graph_memory.py
    auth/
      router.py
      models.py
      schemas.py
      repository.py
      service.py
      dependencies.py
    conversation/
      models.py
      repository.py
      service.py
    chat/
      router.py
      models.py
      schemas.py
      service.py
      sse.py
      event_normalizer.py
    graph/
      state.py
      memory.py
      server.py
      tool_registry.py
```

这个结构的重点是：

- `auth/` 里放认证相关内容
- `conversation/` 里放业务会话与会话归属相关内容
- `chat/` 里放聊天请求、SSE、事件归一化、聊天主流程
- `graph/` 里放 `LangGraph` 图、记忆配置和执行封装
- `infra/graph_memory.py` 负责初始化 checkpointer / store

## 4. 每个业务目录怎么放

### 4.1 `auth/`

负责：

- 注册
- 登录
- JWT 解析
- 当前用户依赖

### 4.2 `conversation/`

负责：

- 会话模型
- 会话归属查询
- 会话元信息管理
- 与业务会话相关的审计视图

说明：

- 该目录不再负责主历史上下文恢复
- 主会话状态由 `LangGraph` 记忆存储恢复

### 4.3 `chat/`

负责：

- `POST /api/v1/agent/chat`
- 请求校验
- SSE 输出
- `astream_events` 事件归一化
- 聊天主链路编排

### 4.4 `graph/`

负责：

- 图输入状态
- 智能体执行
- 记忆存储初始化
- 模型调用和工具调用接入
- `astream_events` 包装

### 4.5 `core/` 和 `infra/`

只放基础能力：

- 配置
- 异常
- 日志
- JWT 安全
- 数据库连接
- Redis 客户端
- 邮件客户端
- 模型客户端
- Graph checkpointer / store 初始化

## 5. 第一批必须先创建的文件

```text
app/main.py
app/core/config.py
app/core/exceptions.py
app/core/security.py
app/infra/db.py
app/infra/graph_memory.py
app/auth/models.py
app/auth/schemas.py
app/auth/repository.py
app/auth/service.py
app/auth/router.py
app/auth/dependencies.py
app/conversation/models.py
app/conversation/repository.py
app/conversation/service.py
app/chat/models.py
app/chat/schemas.py
app/chat/service.py
app/chat/router.py
app/chat/sse.py
app/chat/event_normalizer.py
app/graph/state.py
app/graph/memory.py
app/graph/server.py
```

## 6. 先定义哪些核心模型

### 6.1 前端请求模型

```python
class ChatMessageInput(BaseModel):
    role: Literal["user"] = "user"
    content: str


class ChatRequest(BaseModel):
    conversation_id: UUID
    turn_id: UUID
    message: ChatMessageInput
```

### 6.2 后端内部命令对象

```python
@dataclass(slots=True)
class ChatCommand:
    user_id: str
    conversation_id: UUID
    turn_id: UUID
    input_message: ChatMessageInput
    trace_id: str
```

### 6.3 会话模型

```python
class ConversationModel(BaseModel):
    id: str
    user_id: str
    title: str | None
    created_at: datetime
    updated_at: datetime
```

### 6.4 审计消息模型

```python
class MessageModel(BaseModel):
    id: str
    conversation_id: str
    turn_id: str
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    created_at: datetime
    metadata: dict[str, Any] | None = None
```

说明：

- 这不是前端请求体模型
- 这是后端内部和数据库审计持久化使用的消息模型
- 主历史状态不从这里恢复，而从 `LangGraph` 记忆恢复

## 7. 会话与线程关系如何设计

首版建议采用以下规则：

- 一个业务会话由 `conversation_id` 区分
- 一个请求轮次由 `turn_id` 区分
- 一个 graph 线程使用 `thread_id = str(conversation_id)`
- 会话归属仍由业务表维护
- 线程状态恢复由 `LangGraph` 记忆存储维护


## 8. 第一版需要提供哪些 API

首版推荐提供以下 API：

- `GET /api/v1/health`
- `POST /api/v1/auth/register/send-code`
- `POST /api/v1/auth/register/complete`
- `POST /api/v1/auth/register/resend-code`
- `POST /api/v1/auth/login`
- `POST /api/v1/agent/chat`

其中 `POST /api/v1/agent/chat` 的职责是：

- 校验 JWT
- 校验 `conversation_id`
- 将 `conversation_id` 映射为 `thread_id`
- 调用 `LangGraph Server Layer`
- 使用 `astream_events` 读取事件
- 返回 `SSE`
- 落库本轮 user / assistant / tool 审计消息

## 9. 要不要只写一个 Server 类

如果你想先少写代码，建议只把“智能体执行层”收敛成一个类：

```python
class LangGraphServer:
    async def astream_events(self, input_data: AgentGraphInput, config: RunnableConfig) -> AsyncIterator[dict]:
        ...
```

项目主链路保留下面几个核心角色即可：

- `AuthService`
- `ChatService`
- `LangGraphServer`
- `ConversationRepository`
- `MessageRepository`
- `EventNormalizer`

## 10. 推荐构建顺序

### 阶段 0：先让服务能启动

先做：

- `app/main.py`
- `GET /api/v1/health`
- `core/config.py`
- 基础异常处理
- 基础日志

### 阶段 1：接数据库和依赖注入

先做：

- `infra/db.py`
- `create_async_engine`
- `async_sessionmaker`
- `get_db_session`
- `Alembic`

### 阶段 2：先做用户和认证

先做：

- `UserModel`
- `PendingRegistrationModel`
- `auth/repository.py`
- `JWTBearer`
- `get_current_user`
- `auth/service.py`

### 阶段 3：做业务会话和审计消息存储

先做：

- `ConversationModel`
- `MessageModel`
- `conversation/repository.py`
- `message audit` 写入规则

完成标准：

- 能创建会话
- 能校验某个会话是否属于当前用户
- 能保存本轮 user / assistant / tool 审计消息

### 阶段 4：先接一个最小 `LangGraphServer`

先做：

- `graph/state.py`
- `graph/memory.py`
- `graph/server.py`
- `LangGraph checkpointer / store`
- `astream_events`

完成标准：

- `LangGraphServer` 能接收本轮输入和 `thread_id`
- 能从记忆中恢复线程状态
- 能持续返回内部事件流

### 阶段 5：实现聊天主链路

先做：

- `chat/service.py`
- `chat/event_normalizer.py`
- `POST /api/v1/agent/chat`
- `ChatCommand`
- `StreamingResponse`

完成标准：

- 前端只传本轮消息即可
- 后端能自动恢复 graph 状态
- 能返回流式结果
- 能把本轮审计消息写入数据库

## 11. 写代码时的最小落地路线

1. 写 `main.py` 和健康检查
2. 写数据库 `infra/db.py`
3. 写 `auth/models.py`、`auth/repository.py`、JWT
4. 写 `conversation/models.py` 和会话归属规则
5. 写 `infra/graph_memory.py`
6. 写一个最小 `graph/server.py`
7. 写 `chat/event_normalizer.py`
8. 写 `chat/service.py`
9. 写 `chat/router.py`
10. 跑通一次“前端发一句话，后端流式返回一句话”
11. 再补注册、登录、幂等、工具事件

## 12. 第一版最小伪代码

### 12.1 `LangGraphServer`

```python
class LangGraphServer:
    def build_input(self, command: ChatCommand) -> AgentGraphInput:
        return {
            "message": {
                "role": command.input_message.role,
                "content": command.input_message.content,
            }
        }

    def build_config(self, command: ChatCommand) -> RunnableConfig:
        return {
            "configurable": {
                "thread_id": str(command.conversation_id),
                "user_id": command.user_id,
                "turn_id": str(command.turn_id),
                "trace_id": command.trace_id,
            }
        }

    async def astream_events(self, input_data: AgentGraphInput, config: RunnableConfig) -> AsyncIterator[dict]:
        async for event in self.graph.astream_events(input_data, config=config, version="v2"):
            yield event
```

### 12.2 `ChatService`

```python
class ChatService:
    async def stream(self, command: ChatCommand):
        conversation = await self.conversation_repo.get_by_id(command.conversation_id)
        self._assert_conversation_owner(conversation, command.user_id)

        input_data = self.graph_server.build_input(command)
        config = self.graph_server.build_config(command)

        assistant_text_parts = []
        audit_chunks = []

        async for event in self.graph_server.astream_events(input_data, config):
            chunk = self.event_normalizer.normalize(event, command)
            if chunk is None:
                continue

            audit_chunks.append(chunk)
            if chunk["object"] == "message.delta":
                assistant_text_parts.append(chunk["choices"][0]["delta"].get("content", ""))

            yield self.sse.encode(chunk)

        await self.message_repo.save_audit_turn(
            conversation_id=command.conversation_id,
            turn_id=command.turn_id,
            user_content=command.input_message.content,
            assistant_content="".join(assistant_text_parts),
            chunks=audit_chunks,
        )
        yield self.sse.done()
```

### 12.3 `POST /api/v1/agent/chat`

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

## 13. 结论

如果你现在的目标是“能一步一步把代码写出来”，最合理的方式是：

1. 先把项目壳子跑起来
2. 先接异步数据库
3. 先把用户和 JWT 做完
4. 再把业务会话和审计消息表做好
5. 接入 `LangGraph` 记忆存储
6. 再用 `astream_events + EventNormalizer + /agent/chat` 把主链路串起来

对当前阶段来说，建议把注意力先放在这几个最关键的对象上：

- `ChatRequest`
- `ChatCommand`
- `LangGraphServer`
- `EventNormalizer`
- `ChatService`
- `graph_memory`
