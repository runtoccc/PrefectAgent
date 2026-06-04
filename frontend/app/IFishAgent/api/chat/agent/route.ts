import { NextResponse } from "next/server";

const BACKEND_API_BASE_URL = process.env.BACKEND_API_BASE_URL ?? "http://127.0.0.1:8000";

export async function POST(request: Request) {
  try {
    const authorization = request.headers.get("authorization");

    if (!authorization) {
      return NextResponse.json({ detail: "缺少 Authorization 请求头。" }, { status: 401 });
    }

    const payload = await request.json();

    const response = await fetch(`${BACKEND_API_BASE_URL}/api/v1/chat/agent`, {
      method: "POST",
      headers: {
        Authorization: authorization,
        Accept: "text/event-stream",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
      cache: "no-store",
    });

    if (!response.ok) {
      const errorData = (await response.json().catch(() => ({ detail: "聊天请求失败" }))) as { detail?: string };
      return NextResponse.json({ detail: errorData.detail ?? "聊天请求失败" }, { status: response.status });
    }

    return new Response(response.body, {
      status: response.status,
      headers: {
        "Content-Type": "text/event-stream; charset=utf-8",
        "Cache-Control": "no-cache, no-transform",
        Connection: "keep-alive",
      },
    });
  } catch {
    return NextResponse.json({ detail: "聊天流请求失败，请稍后重试。" }, { status: 500 });
  }
}
