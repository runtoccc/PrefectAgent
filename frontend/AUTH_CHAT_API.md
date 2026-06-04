# Auth 与 Chat API 文档

本文档整理当前后端中 `auth` 与 `chat` 模块的实际输入输出格式，供前端联调用。

## 基础信息

- Base URL: `http://127.0.0.1:8000`
- 所有请求与响应默认使用 `application/json`
- 聊天主接口为 `POST /api/v1/chat/agent`
- 需要鉴权的接口使用请求头：

```http
Authorization: Bearer <access_token>
```

## 通用错误响应

大多数失败响应格式如下：

```json
{
  "detail": "错误信息"
}
```

常见状态码：

- `400 Bad Request`：请求参数不合法，或业务校验失败
- `401 Unauthorized`：未登录、Token 无效、Token 过期
- `403 Forbidden`：请求中的 `user_id` 与当前登录用户不一致
- `500 Internal Server Error`：服务内部错误，例如 LangGraph 初始化失败

## 1. Auth 接口

前缀：`/api/v1/auth`

### 1.1 发送注册验证码

- 方法：`POST`
- 路径：`/api/v1/auth/send-register-code`
- 是否鉴权：否
- 成功状态码：`200`

请求体：

```json
{
  "email": "user@example.com"
}
```

字段说明：

- `email`: string，合法邮箱，且当前未注册

成功响应：

```json
{
  "message": "验证码已发送，请查收邮箱",
  "expire_seconds": 300
}
```

响应字段说明：

- `message`: string，发送结果提示
- `expire_seconds`: number，验证码有效期，单位秒，当前固定 `300`

发送规则：

- 同一邮箱需要间隔 `120` 秒才能再次发送验证码
- 当前验证码有效期仍为 `5` 分钟
- 用户点击发送按钮后，前端发送按钮应立即进入 `120` 秒倒计时
- 倒计时结束前，发送按钮或“重新发送验证码”按钮必须保持禁用，不允许再次点击
- 按钮文案应从 `120` 逐秒倒计时到 `0`，倒计时结束后恢复为 `发送验证码`

失败示例：

```json
{
  "detail": "该邮箱已注册"
}
```

```json
{
  "detail": "同一邮箱需间隔 120 秒后才能再次发送验证码"
}
```

### 1.2 完成注册

- 方法：`POST`
- 路径：`/api/v1/auth/register`
- 是否鉴权：否
- 成功状态码：`201`

请求体：

```json
{
  "email": "user@example.com",
  "password": "12345678",
  "verification_code": "123456"
}
```

字段说明：

- `email`: string，合法邮箱
- `password`: string，长度 `8~20`
- `verification_code`: string，6 位数字验证码

注册规则：

- 必须先成功调用 `POST /api/v1/auth/send-register-code`
- 验证码 5 分钟内有效
- 同一邮箱需要间隔 120 秒才能再次发送验证码
- 超过 120 秒后重新发送验证码时，旧验证码会失效
- 注册成功后，用户会被标记为 `is_verified=true`

成功响应：

```json
{
  "user": {
    "id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
    "email": "user@example.com",
    "role": "user",
    "is_verified": true,
    "last_login_at": "2026-05-25T15:20:11.123456+08:00",
    "created_at": "2026-05-25T15:20:11.123456+08:00",
    "updated_at": "2026-05-25T15:20:11.123456+08:00"
  },
  "tokens": {
    "access_token": "<JWT_ACCESS_TOKEN>",
    "refresh_token": "<JWT_REFRESH_TOKEN>",
    "token_type": "bearer",
    "access_token_expires_in": 3600,
    "refresh_token_expires_in": 604800
  }
}
```

响应字段说明：

- `user.id`: string，UUID
- `user.email`: string
- `user.role`: string，当前可能值为 `admin` 或 `user`
- `user.is_verified`: boolean
- `user.last_login_at`: string|null，ISO 8601 时间
- `user.created_at`: string，ISO 8601 时间
- `user.updated_at`: string，ISO 8601 时间
- `tokens.access_token`: string，后续访问受保护接口使用
- `tokens.refresh_token`: string，用于调用刷新 access_token 接口
- `tokens.token_type`: string，固定为 `bearer`
- `tokens.access_token_expires_in`: number，单位秒
- `tokens.refresh_token_expires_in`: number，单位秒

失败示例：

```json
{
  "detail": "该邮箱已注册"
}
```

```json
{
  "detail": "请先获取邮箱验证码"
}
```

```json
{
  "detail": "验证码错误"
}
```

```json
{
  "detail": "验证码已过期，请重新获取"
}
```

### 1.3 登录

- 方法：`POST`
- 路径：`/api/v1/auth/login`
- 是否鉴权：否
- 成功状态码：`200`

请求体：

```json
{
  "email": "user@example.com",
  "password": "12345678"
}
```

成功响应格式与注册完全一致：

```json
{
  "user": {
    "id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
    "email": "user@example.com",
    "role": "user",
    "is_verified": true,
    "last_login_at": "2026-05-25T15:25:03.123456+08:00",
    "created_at": "2026-05-25T15:20:11.123456+08:00",
    "updated_at": "2026-05-25T15:25:03.123456+08:00"
  },
  "tokens": {
    "access_token": "<JWT_ACCESS_TOKEN>",
    "refresh_token": "<JWT_REFRESH_TOKEN>",
    "token_type": "bearer",
    "access_token_expires_in": 3600,
    "refresh_token_expires_in": 604800
  }
}
```

失败示例：

```json
{
  "detail": "邮箱或密码错误"
}
```

```json
{
  "detail": "邮箱未验证，请先完成邮箱验证"
}
```

### 1.4 发送重置密码验证码

- 方法：`POST`
- 路径：`/api/v1/auth/send-reset-password-code`
- 是否鉴权：否
- 成功状态码：`200`

请求体：

```json
{
  "email": "user@example.com"
}
```

成功响应：

```json
{
  "message": "验证码已发送，请查收邮箱",
  "expire_seconds": 300
}
```

失败示例：

```json
{
  "detail": "该邮箱未注册"
}
```

### 1.5 重置密码

- 方法：`POST`
- 路径：`/api/v1/auth/reset-password`
- 是否鉴权：否
- 成功状态码：`200`

请求体：

```json
{
  "email": "user@example.com",
  "verification_code": "123456",
  "new_password": "NewPassword1"
}
```

成功响应：

```json
{
  "message": "密码重置成功，请重新登录"
}
```

说明：

- 必须先调用 `POST /api/v1/auth/send-reset-password-code`
- 验证码规则与注册验证码一致，5 分钟有效，120 秒内不可重复发送
- 密码重置成功后，服务端会清理该用户当前保存的 refresh token，用户需要重新登录

失败示例：

```json
{
  "detail": "验证码错误"
}
```

```json
{
  "detail": "验证码已过期，请重新获取"
}
```

### 1.6 刷新 Access Token

- 方法：`POST`
- 路径：`/api/v1/auth/refresh`
- 是否鉴权：否
- 成功状态码：`200`

用途：

- 当前端发现 `access_token` 可能过期时，可调用该接口续期
- 服务端会先检查传入的 `access_token` 是否真的过期
- 如果 `access_token` 还没过期，直接原样返回当前 `access_token`
- 如果 `access_token` 已过期，并且 `refresh_token` 合法，则返回一个新的 `access_token`
- `refresh_token` 本次不会轮换，响应中会继续返回原 `refresh_token`

请求体：

```json
{
  "user": {
    "id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
    "email": "user@example.com",
    "role": "user",
    "is_verified": true,
    "last_login_at": "2026-05-25T15:25:03.123456+08:00",
    "created_at": "2026-05-25T15:20:11.123456+08:00",
    "updated_at": "2026-05-25T15:25:03.123456+08:00"
  },
  "access_token": "<JWT_ACCESS_TOKEN>",
  "refresh_token": "<JWT_REFRESH_TOKEN>"
}
```

字段说明：

- `user`: object，直接传注册或登录接口返回的 `user`
- `access_token`: string，当前本地保存的 access token
- `refresh_token`: string，当前本地保存的 refresh token

请求校验规则：

- `user.id`、`user.email`、`user.role` 必须和服务端记录一致
- `access_token` 必须是合法的 access token
- `refresh_token` 必须是合法的 refresh token
- `refresh_token` 必须和当前用户最近一次登录/注册写入服务端的 token 匹配
- `refresh_token` 自身不能过期

成功响应：

返回结构与登录/注册一致：

```json
{
  "user": {
    "id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
    "email": "user@example.com",
    "role": "user",
    "is_verified": true,
    "last_login_at": "2026-05-25T15:25:03.123456+08:00",
    "created_at": "2026-05-25T15:20:11.123456+08:00",
    "updated_at": "2026-05-25T15:25:03.123456+08:00"
  },
  "tokens": {
    "access_token": "<JWT_ACCESS_TOKEN_OR_NEW_ACCESS_TOKEN>",
    "refresh_token": "<JWT_REFRESH_TOKEN>",
    "token_type": "bearer",
    "access_token_expires_in": 3600,
    "refresh_token_expires_in": 604800
  }
}
```

响应说明：

- 如果原 `access_token` 未过期，`tokens.access_token` 就是你传入的原 token
- 如果原 `access_token` 已过期，`tokens.access_token` 是新签发的 token
- `tokens.refresh_token` 仍然是原来的 refresh token

失败示例：

```json
{
  "detail": "refresh_token 不匹配"
}
```

```json
{
  "detail": "refresh_token 已过期"
}
```

## 2. Chat 接口

前缀：`/api/v1/chat`

两个接口都需要：

- 请求头带 `Authorization: Bearer <access_token>`
- 请求体中的 `user_id` 必须与当前登录用户一致

### 2.1 初始化会话

- 方法：`POST`
- 路径：`/api/v1/chat/conversations`
- 是否鉴权：是
- 成功状态码：`200`

用途：

- 在正式聊天前，先创建前后端共用的 `conversation_id`
- 如果你传入的 `conversation_id` 已存在，后端会自动换成新的可用 UUID 返回

请求体：

```json
{
  "user_id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
  "conversation_id": "d0ab6f89-ae69-4535-a4dd-822d3f5d2d4d"
}
```

字段说明：

- `user_id`: string，UUID
- `conversation_id`: string，UUID，通常前端本地先生成一个

成功响应：

```json
{
  "conversation_id": "d0ab6f89-ae69-4535-a4dd-822d3f5d2d4d",
  "user_id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
  "message": "会话初始化成功"
}
```

失败示例：

```json
{
  "detail": "请求中的 user_id 与当前登录用户不一致"
}
```

### 2.2 聊天主接口

- 方法：`POST`
- 路径：`/api/v1/chat/agent`
- 是否鉴权：是
- 成功状态码：`200`
- 响应类型：`text/event-stream`

这是一个 SSE 流式接口，不会一次性返回完整 JSON，而是持续推送多条事件。

请求头建议：

```http
Authorization: Bearer <access_token>
Accept: text/event-stream
Content-Type: application/json
```

#### 2.2.1 请求体总结构

```json
{
  "user_id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
  "conversation_id": "d0ab6f89-ae69-4535-a4dd-822d3f5d2d4d",
  "user_round": 1,
  "message": "你好，帮我总结今天的任务",
  "type": "retry",
  "inherit": {
    "source_conversation_id": "d0ab6f89-ae69-4535-a4dd-822d3f5d2d4d",
    "source_user_round": 1
  }
}
```

字段说明：

- `user_id`: string，UUID，必填
- `conversation_id`: string，UUID，必填
- `message`: string，必填，最少 1 个字符
- `type`: string，必填，可选值：
  - `run`
  - `retry`
  - `restart`
- `user_round`: number|null，根据 `type` 决定是否必填，最小值为 `1`
- `inherit`: object|null，仅 `restart` 使用

#### 2.2.2 不同 type 的入参规则

`type=run`

请求体示例：

```json
{
  "user_id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
  "conversation_id": "d0ab6f89-ae69-4535-a4dd-822d3f5d2d4d",
  "message": "帮我写一个周报",
  "type": "run"
}
```

规则：

- 不允许传 `user_round`
- 不允许传 `inherit`
- 后端会自动计算当前这轮的 `user_round`

`type=retry`

请求体示例：

```json
{
  "user_id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
  "conversation_id": "d0ab6f89-ae69-4535-a4dd-822d3f5d2d4d",
  "user_round": 2,
  "message": "重新回答上一轮问题",
  "type": "retry"
}
```

规则：

- 必须传 `user_round`
- 不允许传 `inherit`
- 用于重试某一轮

`type=restart`

请求体示例：

```json
{
  "user_id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
  "conversation_id": "8d8ec98c-c91b-4c6d-bfd2-a8b9f16b7e6e",
  "user_round": 3,
  "message": "基于这里继续往下分析",
  "type": "restart",
  "inherit": {
    "source_conversation_id": "d0ab6f89-ae69-4535-a4dd-822d3f5d2d4d",
    "source_user_round": 2
  }
}
```

规则：

- 必须传 `user_round`
- 必须传 `inherit`
- `inherit.source_conversation_id`: string，UUID，表示从哪个历史会话继承上下文
- `inherit.source_user_round`: number，最小值为 `1`

#### 2.2.3 参数校验失败示例

例如 `type=run` 却传了 `user_round`：

```json
{
  "detail": "type=run 时不允许传 user_round。"
}
```

例如会话不存在或不属于当前用户：

```json
{
  "detail": "当前会话不存在，或不属于当前用户。"
}
```

## 3. SSE 返回格式

`POST /api/v1/chat/agent` 返回的是标准 SSE。

单条消息格式：

```text
event: 事件名
data: JSON字符串

```

前端需要按事件流逐条消费。

### 3.1 事件公共字段

除了事件特有字段外，大多数事件都包含以下公共字段：

```json
{
  "conversation_id": "d0ab6f89-ae69-4535-a4dd-822d3f5d2d4d",
  "user_id": "6f7c0b8e-b56d-4c55-95ae-7c89e4f98363",
  "user_round": 1,
  "request_type": "run",
  "event": "on_chat_model_stream",
  "timestamp": "2026-05-25T07:40:01.123456+00:00"
}
```

字段说明：

- `conversation_id`: string
- `user_id`: string
- `user_round`: number
- `request_type`: string，值为 `run`、`retry`、`restart`
- `event`: string，当前事件名
- `timestamp`: string，UTC ISO 8601 时间

### 3.2 当前会出现的节点

当前后端会发出主图与子图两层节点事件，前端应统一按 `node_name + node_run_id` 渲染。

主图节点：

- `classify_request`
- `general_qa`
- `run_kg_subgraph`
- `compress_context`

子图节点：

- `kg_react_thinker`
- `kg_tool_executor`
- `kg_tool_error_handler`
- `kg_context_compressor`
- `kg_evidence_assembler`
- `kg_finalize`
- `kg_react_memory_summarizer`

补充说明：

- LangGraph 内部保留节点 `__start__` / `__end__` 不会下发给前端
- 子图节点会和主图节点一起出现在同一条 SSE 流中
- `run_kg_subgraph` 本身是主图节点，而 `kg_*` 节点是它内部触发的子图节点
- `kg_context_compressor` 是子图内部的周期性上下文压缩节点，不会在每一步都运行，而是按后端设定的固定轮数触发
- `kg_react_memory_summarizer` 是子图结束后的长期记忆摘要节点，用于把本轮 ReAct 思路、工具结论、错误与修正经验压缩后回传主图

### 3.3 `node_start`

表示某个主图或子图节点开始执行。

前端建议在收到 `node_start` 时立即创建一个新的节点卡片，并将后续同一 `node_run_id` 的事件都归到这张卡片中。

```text
event: node_start
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"node_start","name":"kg_react_thinker","node_name":"kg_react_thinker","node_run_id":"run-node-001","timestamp":"2026-05-31T07:40:01.123456+00:00"}

```

字段补充：

- `name`: string，节点名称
- `node_name`: string，节点名称，和 `name` 一致，建议前端统一使用这个字段做卡片归属
- `node_run_id`: string|null，当前节点这一次执行的唯一标识

### 3.4 `node_end`

表示某个主图或子图节点执行结束。

```text
event: node_end
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"node_end","name":"compress_context","node_name":"compress_context","node_run_id":"run-node-002","node_output":{"summary":"...","round_count":5,"message_count":12},"timestamp":"2026-05-31T07:40:03.123456+00:00"}

```

字段补充：

- `node_name`: string，节点名称
- `node_run_id`: string|null，与 `node_start` 对应
- `node_output`: object|null，节点结束时的轻量摘要

常见 `node_output` 示例：

- `classify_request`：`mode`、`classify_result`、`round_count`
- `general_qa`：`message_count`、`round_count`
- `run_kg_subgraph`：`message_count`、`round_count`
- `kg_tool_executor`：`message_count`、`tools_name`
- `kg_tool_error_handler`：`message_count`
- `kg_context_compressor`：`react_summary`、`message_count`
- `kg_evidence_assembler`：`evidence_count`
- `kg_react_memory_summarizer`：`react_summary`
- `compress_context`：`summary`、`round_count`、`message_count`

### 3.2.1 子图记忆与摘要行为

当前后端对 KG 子图采用“两层记忆”：

- 子图内部阶段性记忆
  - 子图不会在每一次 `kg_react_thinker` 或 `kg_tool_executor` 后立刻压缩
  - 而是在达到后端设定的固定轮数后，进入 `kg_context_compressor`
  - 这个节点会把较早阶段的完整 ReAct 过程压缩为阶段性摘要，并删除对应旧消息
- 子图结束时长期记忆
  - 在 `kg_finalize` 之后，还会进入 `kg_react_memory_summarizer`
  - 这个节点会把本轮子图的整体推理思路、每一步工具结论、重要错误与修正、最终结论压缩成一段长期记忆摘要
  - 该摘要随后会作为一条独立的系统记忆消息回传主图

前端需要注意：

- 子图最终返回给主图的“长期记忆摘要”和“最终回答”是两条分开的消息
- 后端不再把工具名、摘要前缀或说明文字拼接进最终回答正文
- 因此前端如果后续读取主图消息或调试流日志，可能会看到：
  - 一条 `SystemMessage` 类型的 KG 子图长期记忆
  - 一条真正面向用户的最终 `AIMessage`
- 对于用户展示，一般只展示最终 `AIMessage`；摘要消息更适合当作内部记忆或开发调试信息

### 3.5 `on_chat_model_start`

表示某个节点内部开始调用大模型。

```text
event: on_chat_model_start
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"on_chat_model_start","name":"deepseek-chat","model_name":"deepseek-chat","node_name":"classify_request","node_run_id":"run-node-001","model_input":{"message_count":3,"messages":[...]},"timestamp":"2026-05-31T07:40:01.123456+00:00"}

```

字段补充：

- `name`: string|null，当前模型 runnable 名称
- `model_name`: string|null，通常与 `name` 一致
- `node_name`: string|null，当前模型调用属于哪个节点
- `node_run_id`: string|null，当前模型调用属于哪个节点执行实例
- `model_input`: object|list|string|null，模型输入摘要

### 3.6 `on_chat_model_stream`

表示模型流式输出。

会分成两种 `kind`：

- `reasoning`：推理过程文本
- `content`：正式回复文本

前端收到这类事件时，需要根据 `node_run_id` 将内容追加到对应节点卡片内部。

`reasoning` 示例：

```text
event: on_chat_model_stream
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"on_chat_model_stream","name":"deepseek-chat","model_name":"deepseek-chat","node_name":"kg_finalize","node_run_id":"run-node-005","kind":"reasoning","content":"我先整理当前证据...","timestamp":"2026-05-31T07:40:01.123456+00:00"}

```

`content` 示例：

```text
event: on_chat_model_stream
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"on_chat_model_stream","name":"deepseek-chat","model_name":"deepseek-chat","node_name":"kg_finalize","node_run_id":"run-node-005","kind":"content","content":"这是最终回答内容","timestamp":"2026-05-31T07:40:02.123456+00:00"}

```

字段补充：

- `name`: string|null，当前模型 runnable 名称
- `model_name`: string|null，通常与 `name` 一致
- `node_name`: string|null，当前流式内容所属节点
- `node_run_id`: string|null，当前流式内容所属节点执行实例
- `kind`: string，`reasoning` 或 `content`
- `content`: string，流式文本片段

前端渲染建议：

- 在节点卡片内部渲染两个分区：
  - `reasoning`
  - `content`
- 两者都按追加文本的方式流式更新

### 3.7 `on_chat_model_end`

表示某个节点内部的大模型调用结束。

```text
event: on_chat_model_end
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"on_chat_model_end","name":"deepseek-chat","model_name":"deepseek-chat","node_name":"general_qa","node_run_id":"run-node-003","model_output":{"content":"最终回复","additional_kwargs":{"reasoning_content":"..."},"tool_calls":[]},"timestamp":"2026-05-31T07:40:03.123456+00:00"}

```

字段补充：

- `name`: string|null，当前模型 runnable 名称
- `model_name`: string|null，通常与 `name` 一致
- `node_name`: string|null，当前模型调用所属节点
- `node_run_id`: string|null，当前模型调用所属节点执行实例
- `model_output`: object|string|list|null，模型输出摘要

### 3.8 `on_tool_start`

表示某个工具开始执行。

前端只需要消费这里返回的 `tool_call_id`，不需要额外处理模型流中的 `tool_call_chunks`。

```text
event: on_tool_start
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"on_tool_start","name":"get_gene_literature_evidence","node_name":"kg_tool_executor","node_run_id":"run-node-004","tool_call_id":"call_xxx","tool_input":{"gene":"tp53","limit":10},"timestamp":"2026-05-31T07:40:02.123456+00:00"}

```

字段补充：

- `name`: string|null，工具名
- `node_name`: string|null，当前工具事件属于哪个节点卡片
- `node_run_id`: string|null，当前工具事件属于哪个节点执行实例
- `tool_call_id`: string|null，当前工具调用的唯一标识
- `tool_input`: object|string|number|boolean|null，工具输入

### 3.9 `on_tool_end`

表示某个工具执行完成。

```text
event: on_tool_end
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"on_tool_end","name":"get_gene_literature_evidence","node_name":"kg_tool_executor","node_run_id":"run-node-004","tool_call_id":"call_xxx","tool_output":[{"chunk_id":"...","evidence":"...","source_pmid":"..."}],"timestamp":"2026-05-31T07:40:03.123456+00:00"}

```

字段补充：

- `name`: string|null，工具名
- `node_name`: string|null，当前工具事件属于哪个节点卡片
- `node_run_id`: string|null，当前工具事件属于哪个节点执行实例
- `tool_call_id`: string|null，与 `on_tool_start` 对应的工具调用唯一标识
- `tool_output`: object|string|number|boolean|null，工具输出

### 3.10 节点卡片渲染建议

推荐前端按“节点卡片”组织整个流式过程，而不是按全局时间线平铺。

推荐卡片结构：

- 卡片头部：
  - 节点名称 `node_name`
  - 节点状态：`running` / `done` / `error`
  - 节点摘要：可直接展示 `node_end.node_output`
- 卡片内容：
  - 工具调用列表
  - 模型 `reasoning`
  - 模型 `content`
- 卡片行为：
  - 默认展开当前正在运行的节点
  - 已结束节点可自动折叠

推荐前端维护的数据结构：

```ts
type ToolLog = {
  toolCallId: string | null;
  name: string | null;
  status: "running" | "done";
  input?: unknown;
  output?: unknown;
};

type NodeCard = {
  nodeRunId: string;
  nodeName: string;
  status: "running" | "done" | "error";
  startedAt?: string;
  endedAt?: string;
  summary?: Record<string, unknown>;
  reasoningText: string;
  contentText: string;
  tools: ToolLog[];
};
```

推荐事件处理规则：

1. 收到 `node_start`
   - 创建一张新的节点卡片
   - 设为当前激活卡片
2. 收到 `on_tool_start`
   - 按 `node_run_id` 找卡片
   - 在卡片内新增工具记录
3. 收到 `on_tool_end`
   - 按 `tool_call_id` 或最近未结束工具记录回填输出
4. 收到 `on_chat_model_stream`
   - 按 `node_run_id` 找卡片
   - `kind=reasoning` 追加到思考区
   - `kind=content` 追加到回答区
5. 收到 `node_end`
   - 结束对应卡片
   - 写入 `node_output`
   - 等待下一个 `node_start`

### 3.11 `done`

表示本次流结束。

```text
event: done
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"done","timestamp":"2026-05-25T07:40:05.123456+00:00"}

```

前端通常可以在收到 `done` 后结束本轮加载状态。

### 3.12 `error`

表示流式处理过程中发生异常。

```text
event: error
data: {"conversation_id":"...","user_id":"...","user_round":1,"request_type":"run","event":"error","message":"错误说明","error_type":"ValueError","timestamp":"2026-05-25T07:40:05.123456+00:00"}

```

字段补充：

- `message`: string，错误信息
- `error_type`: string，异常类型名

## 4. 前端接入建议

推荐调用顺序：

1. 调 `POST /api/v1/auth/send-register-code` 获取邮箱验证码
2. 调 `POST /api/v1/auth/register`，携带 `email`、`password`、`verification_code`
3. 保存 `user`、`access_token`、`refresh_token`
4. 忘记密码时，先调 `POST /api/v1/auth/send-reset-password-code`，再调 `POST /api/v1/auth/reset-password`
5. 在 `access_token` 过期前后，按需调用 `POST /api/v1/auth/refresh`
6. 调 `POST /api/v1/chat/conversations` 获取最终可用的 `conversation_id`
7. 调 `POST /api/v1/chat/agent` 并按 SSE 流式消费事件

验证码按钮交互建议：

- 用户点击发送按钮后，前端立刻开始 `120` 秒倒计时
- 倒计时未结束前，发送按钮或“重新发送验证码”按钮保持禁用，不允许再次点击
- 按钮文案显示为 `120s`、`119s` ... `1s`、`0s`
- 倒计时结束后，前端才允许用户再次发送验证码
- 倒计时结束后，按钮文案恢复为 `发送验证码`
- 如果接口发送失败，前端可按产品交互决定是否重置倒计时；当前推荐仍以服务端 `120` 秒限制为准
- 如果接口返回 `同一邮箱需间隔 120 秒后才能再次发送验证码`，前端应继续保持禁用并提示用户等待倒计时结束

推荐前端最少维护这些状态：

- `user.id`
- `user.email`
- `user.role`
- `tokens.access_token`
- `tokens.refresh_token`
- 当前 `conversation_id`
- 当前会话的消息列表
- 当前轮次的节点卡片列表
- 当前激活的 `node_run_id`
- 当前轮次的流式状态，例如 `done`、`error`

## 5. 最小可用示例

### 5.1 发送注册验证码

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/auth/send-register-code" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com"
  }'
```

### 5.2 完成注册

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/auth/register" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "12345678",
    "verification_code": "123456"
  }'
```

### 5.3 登录

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "password": "12345678"
  }'
```

### 5.4 创建会话

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/chat/conversations" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <access_token>" \
  -d '{
    "user_id": "<user_id>",
    "conversation_id": "<uuid>"
  }'
```

### 5.5 发送重置密码验证码

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/auth/send-reset-password-code" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com"
  }'
```

### 5.6 重置密码

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/auth/reset-password" \
  -H "Content-Type: application/json" \
  -d '{
    "email": "user@example.com",
    "verification_code": "123456",
    "new_password": "NewPassword1"
  }'
```

### 5.7 刷新 Access Token

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/auth/refresh" \
  -H "Content-Type: application/json" \
  -d '{
    "user": {
      "id": "<user_id>",
      "email": "user@example.com",
      "role": "user",
      "is_verified": true,
      "last_login_at": "2026-05-25T15:25:03.123456+08:00",
      "created_at": "2026-05-25T15:20:11.123456+08:00",
      "updated_at": "2026-05-25T15:25:03.123456+08:00"
    },
    "access_token": "<access_token>",
    "refresh_token": "<refresh_token>"
  }'
```

### 5.8 发起聊天

```bash
curl -N -X POST "http://127.0.0.1:8000/api/v1/chat/agent" \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -H "Authorization: Bearer <access_token>" \
  -d '{
    "user_id": "<user_id>",
    "conversation_id": "<conversation_id>",
    "message": "你好",
    "type": "run"
  }'
```
