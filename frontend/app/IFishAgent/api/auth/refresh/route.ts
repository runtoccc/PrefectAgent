import { NextResponse } from "next/server";

import type { AuthResponse, AuthSession } from "@/app/IFishAgent/types/auth/auth";

const BACKEND_API_BASE_URL = process.env.BACKEND_API_BASE_URL ?? "http://127.0.0.1:8000";

function normalizeDetail(detail: unknown) {
  if (typeof detail === "string" && detail.trim()) {
    return detail;
  }

  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (!item || typeof item !== "object") {
          return String(item);
        }

        const record = item as Record<string, unknown>;
        const path = Array.isArray(record.loc) ? record.loc.join(".") : "body";
        const message = typeof record.msg === "string" ? record.msg : JSON.stringify(record);
        return `${path}: ${message}`;
      })
      .join("; ");
  }

  if (detail && typeof detail === "object") {
    return JSON.stringify(detail);
  }

  return "刷新 access token 失败";
}

export async function POST(request: Request) {
  try {
    const payload = (await request.json()) as AuthSession;

    const response = await fetch(`${BACKEND_API_BASE_URL}/api/v1/auth/refresh`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        user: payload.user,
        access_token: payload.tokens.access_token,
        refresh_token: payload.tokens.refresh_token,
      }),
      cache: "no-store",
    });

    const data = (await response.json()) as AuthResponse | { detail?: unknown };

    if (!response.ok) {
      return NextResponse.json(
        {
          detail: "detail" in data ? normalizeDetail(data.detail) : "刷新 access token 失败",
        },
        { status: response.status },
      );
    }

    return NextResponse.json(data, { status: 200 });
  } catch {
    return NextResponse.json({ detail: "刷新 access token 请求失败，请稍后重试。" }, { status: 500 });
  }
}
