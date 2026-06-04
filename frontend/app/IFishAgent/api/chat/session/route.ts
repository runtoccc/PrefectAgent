import { NextResponse } from "next/server";

import type { ConversationInitRequest, ConversationInitResponse } from "@/app/IFishAgent/types/chat/chat";

const BACKEND_API_BASE_URL = process.env.BACKEND_API_BASE_URL ?? "http://127.0.0.1:8000";

export async function POST(request: Request) {
  try {
    const authorization = request.headers.get("authorization");

    if (!authorization) {
      return NextResponse.json({ detail: "缺少 Authorization 请求头。" }, { status: 401 });
    }

    const payload = (await request.json()) as ConversationInitRequest;

    const response = await fetch(`${BACKEND_API_BASE_URL}/api/v1/chat/conversations`, {
      method: "POST",
      headers: {
        Authorization: authorization,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
      cache: "no-store",
    });

    const data = (await response.json()) as ConversationInitResponse | { detail?: string };

    if (!response.ok) {
      return NextResponse.json(
        {
          detail: "detail" in data ? data.detail : "会话初始化失败",
        },
        { status: response.status },
      );
    }

    return NextResponse.json(data, { status: 200 });
  } catch {
    return NextResponse.json({ detail: "会话初始化请求失败，请稍后重试。" }, { status: 500 });
  }
}
