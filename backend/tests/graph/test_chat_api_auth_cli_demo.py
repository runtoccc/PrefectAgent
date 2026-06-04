from __future__ import annotations
import readline
import asyncio
import sys
import threading
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4
import json
current_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(current_dir.parent.parent))


DEFAULT_BASE_URL = "http://127.0.0.1:8000"


def _request_json_sync(
    *,
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
) -> tuple[int, dict[str, Any]]:
    request_headers = {"Content-Type": "application/json"}
    if headers:
        request_headers.update(headers)

    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")

    request = Request(
        url=url,
        data=data,
        headers=request_headers,
        method=method,
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except HTTPError as exc:
        body = exc.read().decode("utf-8")
        try:
            error_payload = json.loads(body) if body else {}
        except json.JSONDecodeError:
            error_payload = {"detail": body or str(exc)}
        return exc.code, error_payload


async def request_json(
    *,
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 60.0,
) -> tuple[int, dict[str, Any]]:
    return await asyncio.to_thread(
        _request_json_sync,
        method=method,
        url=url,
        payload=payload,
        headers=headers,
        timeout=timeout,
    )


def _stream_sse_sync(
    *,
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: float = 300.0,
):
    request_headers = {
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    if headers:
        request_headers.update(headers)

    request = Request(
        url=url,
        data=json.dumps(payload).encode("utf-8"),
        headers=request_headers,
        method="POST",
    )
    with urlopen(request, timeout=timeout) as response:
        event_name = None
        data_lines: list[str] = []

        for raw_line in response:
            line = raw_line.decode("utf-8").rstrip("\r\n")
            if not line:
                if event_name is not None and data_lines:
                    yield event_name, "\n".join(data_lines)
                event_name = None
                data_lines = []
                continue

            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
                continue

            if line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())


async def stream_sse(
    *,
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: float = 300.0,
):
    queue: asyncio.Queue[tuple[str | None, Any]] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def producer() -> None:
        try:
            for event_name, data_text in _stream_sse_sync(
                url=url,
                payload=payload,
                headers=headers,
                timeout=timeout,
            ):
                asyncio.run_coroutine_threadsafe(
                    queue.put((event_name, data_text)),
                    loop,
                ).result()
        except Exception as exc:
            asyncio.run_coroutine_threadsafe(queue.put((None, exc)), loop).result()
        finally:
            asyncio.run_coroutine_threadsafe(queue.put((None, None)), loop).result()

    threading.Thread(target=producer, daemon=True).start()

    while True:
        event_name, payload_or_exc = await queue.get()
        if event_name is None:
            if payload_or_exc is None:
                break
            raise payload_or_exc
        yield event_name, payload_or_exc


def print_error(prefix: str, payload: dict[str, Any]) -> None:
    detail = payload.get("detail", payload)
    print(f"{prefix}: {detail}")


def emit_stream_chunk(current_label: str | None, label: str, text: str) -> str | None:
    if not text:
        return current_label
    if current_label != label:
        if current_label is not None:
            print()
        print(f"[{label}] ", end="", flush=True)
    print(text, end="", flush=True)
    return label


async def prompt_input(prompt: str) -> str:
    return (await asyncio.to_thread(input, prompt)).strip()


async def prompt_base_url() -> str:
    user_input = await prompt_input(f"API 地址（默认 {DEFAULT_BASE_URL}）> ")
    return user_input or DEFAULT_BASE_URL


async def register(base_url: str) -> None:
    print("=== 注册 ===")
    email = await prompt_input("邮箱> ")
    password = await prompt_input("密码（至少 8 位）> ")
    status_code, payload = await request_json(
        method="POST",
        url=f"{base_url}/api/v1/auth/register",
        payload={
            "email": email,
            "password": password,
        },
    )
    if status_code != 201:
        print_error("注册失败", payload)
        return

    user = payload.get("user", {})
    print(f"注册成功，user_id={user.get('id')}，请继续登录。")


async def login(base_url: str) -> tuple[str, str] | None:
    print("=== 登录 ===")
    email = await prompt_input("邮箱> ")
    password = await prompt_input("密码> ")
    status_code, payload = await request_json(
        method="POST",
        url=f"{base_url}/api/v1/auth/login",
        payload={
            "email": email,
            "password": password,
        },
    )
    if status_code != 200:
        print_error("登录失败", payload)
        return None

    user = payload.get("user", {})
    tokens = payload.get("tokens", {})
    access_token = tokens.get("access_token")
    user_id = user.get("id")
    if not access_token or not user_id:
        print("登录失败: 响应中缺少 token 或 user_id。")
        return None

    print(f"登录成功，user_id={user_id}")
    return access_token, user_id


async def create_conversation(base_url: str, token: str, user_id: str) -> str | None:
    requested_conversation_id = str(uuid4())
    status_code, payload = await request_json(
        method="POST",
        url=f"{base_url}/api/v1/chat/conversations",
        payload={
            "user_id": user_id,
            "conversation_id": requested_conversation_id,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    if status_code != 200:
        print_error("创建会话失败", payload)
        return None

    conversation_id = payload.get("conversation_id")
    if not conversation_id:
        print("创建会话失败: 响应中缺少 conversation_id。")
        return None

    print(f"已创建会话: conversation_id={conversation_id}")
    return conversation_id


async def handle_chat_stream(
    base_url: str,
    token: str,
    user_id: str,
    conversation_id: str,
) -> None:
    print("=== 开始对话 ===")
    print("输入 exit() 退出。\n")

    while True:
        user_message = await prompt_input("User> ")
        if user_message == "exit()":
            print("退出。")
            return
        if not user_message:
            continue

        try:
            print("请求已发送，等待响应...")
            current_stream_label: str | None = None
            async for event_name, data_text in stream_sse(
                url=f"{base_url}/api/v1/chat/agent",
                payload={
                    "user_id": user_id,
                    "conversation_id": conversation_id,
                    "message": user_message,
                    "type": "run",
                },
                headers={"Authorization": f"Bearer {token}"},
            ):
                try:
                    payload = json.loads(data_text)
                except json.JSONDecodeError:
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    print(f"[{event_name}] {data_text}")
                    continue

                if event_name == "on_chat_model_stream":
                    kind = payload.get("kind")
                    content = payload.get("content", "")
                    if kind == "reasoning" and content:
                        current_stream_label = emit_stream_chunk(
                            current_stream_label,
                            "reasoning",
                            content,
                        )
                    elif kind == "content" and content:
                        current_stream_label = emit_stream_chunk(
                            current_stream_label,
                            "content",
                            content,
                        )
                    continue

                if event_name == "on_tool_start":
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    print(
                        "[tool_start] "
                        f"name={payload.get('name')} "
                        f"input={json.dumps(payload.get('tool_input'), ensure_ascii=False)}"
                    )
                    continue

                if event_name == "on_tool_end":
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    print(
                        "[tool_end] "
                        f"name={payload.get('name')} "
                        f"output={json.dumps(payload.get('tool_output'), ensure_ascii=False)}"
                    )
                    continue

                if event_name in {"node_start", "node_end"}:
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    print(f"[{event_name}] name={payload.get('name')}")
                    continue

                if event_name == "error":
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    print(
                        "[error] "
                        f"type={payload.get('error_type')} "
                        f"message={payload.get('message')}"
                    )
                    continue

                if event_name == "done":
                    if current_stream_label is not None:
                        print()
                        current_stream_label = None
                    print("[done]")
                    continue

                if current_stream_label is not None:
                    print()
                    current_stream_label = None
                print(f"[{event_name}] {json.dumps(payload, ensure_ascii=False)}")
            print()
        except HTTPError as exc:
            body = await asyncio.to_thread(exc.read)
            body = body.decode("utf-8")
            try:
                payload = json.loads(body) if body else {}
            except json.JSONDecodeError:
                payload = {"detail": body or str(exc)}
            print_error("聊天请求失败", payload)
        except URLError as exc:
            print(f"网络错误: {exc}")


async def run_cli() -> None:
    base_url = DEFAULT_BASE_URL

    while True:
        print("\n=== 认证菜单 ===")
        print("1. 注册")
        print("2. 登录")
        print("3. 返回并重新输入 API 地址")
        print("4. 退出")
        choice = await prompt_input("请选择> ")

        if choice == "1":
            await register(base_url)
            continue

        if choice == "2":
            login_result = await login(base_url)
            if login_result is None:
                continue

            token, user_id = login_result
            conversation_id = await create_conversation(base_url, token, user_id)
            if conversation_id is None:
                continue

            await handle_chat_stream(base_url, token, user_id, conversation_id)
            return

        if choice == "3":
            base_url = await prompt_base_url()
            continue

        if choice == "4" or choice == "exit()":
            print("退出。")
            return

        print("无效输入，请重新选择。")


if __name__ == "__main__":
    asyncio.run(run_cli())
