import { NextResponse } from "next/server";

import type { ActionMessageResponse, ResetPasswordPayload } from "@/app/IFishAgent/types/auth/auth";

const BACKEND_API_BASE_URL = process.env.BACKEND_API_BASE_URL ?? "http://127.0.0.1:8000";

export async function POST(request: Request) {
  try {
    const payload = (await request.json()) as ResetPasswordPayload;

    const response = await fetch(`${BACKEND_API_BASE_URL}/api/v1/auth/reset-password`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
      cache: "no-store",
    });

    const data = (await response.json()) as ActionMessageResponse | { detail?: string };

    if (!response.ok) {
      return NextResponse.json(
        {
          detail: "detail" in data ? data.detail : "Failed to reset password.",
        },
        { status: response.status },
      );
    }

    return NextResponse.json(data, { status: 200 });
  } catch {
    return NextResponse.json({ detail: "Failed to reset password. Please try again later." }, { status: 500 });
  }
}
