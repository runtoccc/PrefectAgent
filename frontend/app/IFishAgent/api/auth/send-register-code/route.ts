import { NextResponse } from "next/server";

import type {
  SendRegisterCodePayload,
  SendRegisterCodeResponse,
} from "@/app/IFishAgent/types/auth/auth";

const BACKEND_API_BASE_URL = process.env.BACKEND_API_BASE_URL ?? "http://127.0.0.1:8000";

export async function POST(request: Request) {
  try {
    const payload = (await request.json()) as SendRegisterCodePayload;

    const response = await fetch(`${BACKEND_API_BASE_URL}/api/v1/auth/send-register-code`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
      cache: "no-store",
    });

    const data = (await response.json()) as SendRegisterCodeResponse | { detail?: string };

    if (!response.ok) {
      return NextResponse.json(
        {
          detail: "detail" in data ? data.detail : "验证码发送失败",
        },
        { status: response.status },
      );
    }

    return NextResponse.json(data, { status: 200 });
  } catch {
    return NextResponse.json({ detail: "验证码发送失败，请稍后重试。" }, { status: 500 });
  }
}
