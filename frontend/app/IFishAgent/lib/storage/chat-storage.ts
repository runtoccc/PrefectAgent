import type { ChatStorageState } from "@/app/IFishAgent/types/chat/chat";

const STORAGE_KEY = "ifishagent-chat-state";

export function loadChatStorage(): ChatStorageState | null {
  if (typeof window === "undefined") {
    return null;
  }

  const rawValue = window.localStorage.getItem(STORAGE_KEY);

  if (!rawValue) {
    return null;
  }

  try {
    return JSON.parse(rawValue) as ChatStorageState;
  } catch {
    return null;
  }
}

export function saveChatStorage(state: ChatStorageState) {
  if (typeof window === "undefined") {
    return;
  }

  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
}
