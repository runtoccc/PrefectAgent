import type { AuthResponse, AuthSession } from "@/app/IFishAgent/types/auth/auth";
import type { SidebarUser } from "@/app/IFishAgent/types/user/user";

const AUTH_STORAGE_KEY = "ifishagent-auth-session";
const AUTH_EVENT_NAME = "ifishagent-auth-changed";

function notifyAuthChange() {
  if (typeof window === "undefined") {
    return;
  }

  window.dispatchEvent(new Event(AUTH_EVENT_NAME));
}

export function loadAuthSession(): AuthSession | null {
  if (typeof window === "undefined") {
    return null;
  }

  const rawValue = window.localStorage.getItem(AUTH_STORAGE_KEY);

  if (!rawValue) {
    return null;
  }

  try {
    return JSON.parse(rawValue) as AuthSession;
  } catch {
    return null;
  }
}

export function saveAuthSession(session: AuthSession) {
  if (typeof window === "undefined") {
    return;
  }

  window.localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(session));
  notifyAuthChange();
}

export async function refreshAuthSession(session: AuthSession): Promise<AuthSession> {
  const response = await fetch("/IFishAgent/api/auth/refresh", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(session),
  });

  const data = (await response.json().catch(() => ({ detail: "刷新 access token 失败" }))) as
    | AuthResponse
    | { detail?: string };

  if (!response.ok) {
    throw new Error("detail" in data ? data.detail ?? "刷新 access token 失败" : "刷新 access token 失败");
  }

  const nextSession = data as AuthSession;
  saveAuthSession(nextSession);
  return nextSession;
}

export function clearAuthSession() {
  if (typeof window === "undefined") {
    return;
  }

  window.localStorage.removeItem(AUTH_STORAGE_KEY);
  notifyAuthChange();
}

export function readSidebarUser(): SidebarUser | null {
  const session = loadAuthSession();

  if (!session) {
    return null;
  }

  return {
    id: session.user.id,
    email: session.user.email,
    avatarFallback: session.user.email.slice(0, 1).toUpperCase(),
  };
}

export function subscribeAuthChange(callback: () => void) {
  if (typeof window === "undefined") {
    return () => undefined;
  }

  const handleStorage = (event: StorageEvent) => {
    if (event.key === AUTH_STORAGE_KEY) {
      callback();
    }
  };

  window.addEventListener("storage", handleStorage);
  window.addEventListener(AUTH_EVENT_NAME, callback);

  return () => {
    window.removeEventListener("storage", handleStorage);
    window.removeEventListener(AUTH_EVENT_NAME, callback);
  };
}
