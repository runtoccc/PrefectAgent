"use client";

import { Menu, X } from "lucide-react";
import { useState } from "react";

import { ConversationPanel } from "@/app/IFishAgent/Chat/_components/conversation/ConversationPanel";
import { Sidebar } from "@/app/IFishAgent/Chat/_components/sidebar/Sidebar";
import { useChatState } from "@/app/IFishAgent/store/chat/use-chat-state";

export function ChatShell() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const {
    activeConversation,
    historyConversations,
    createNewChat,
    deleteConversation,
    draft,
    hydrated,
    isStreaming,
    sendMessage,
    setActiveConversationId,
    setDraft,
  } = useChatState();

  return (
    <main className="h-screen overflow-hidden bg-[var(--background)]">
      <button
        type="button"
        onClick={() => setSidebarOpen((current) => !current)}
        className="fixed left-4 top-4 z-40 inline-flex h-11 w-11 items-center justify-center rounded-full border border-[var(--border)] bg-white text-black shadow-[0_10px_24px_rgba(15,23,42,0.08)] xl:hidden"
        aria-label={sidebarOpen ? "关闭侧边栏" : "打开侧边栏"}
      >
        {sidebarOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
      </button>

      <div
        className={[
          "fixed inset-y-0 left-0 z-30 hidden bg-white transition-[width] duration-200 xl:block",
          sidebarCollapsed ? "w-[96px]" : "w-[380px]",
        ].join(" ")}
      >
        <Sidebar
          className="h-full"
          collapsed={sidebarCollapsed}
          conversations={historyConversations}
          activeConversationId={activeConversation?.id ?? null}
          onCreateNewChat={createNewChat}
          onDeleteConversation={deleteConversation}
          onSelectConversation={setActiveConversationId}
          onToggleCollapse={() => setSidebarCollapsed((current) => !current)}
        />
      </div>

      {sidebarOpen ? (
        <div className="fixed inset-0 z-20 bg-black/12 xl:hidden" onClick={() => setSidebarOpen(false)} aria-hidden="true" />
      ) : null}

      <div
        className={[
          "fixed inset-y-0 left-0 z-30 w-[320px] bg-white transition-transform duration-200 xl:hidden",
          sidebarOpen ? "translate-x-0" : "-translate-x-full",
        ].join(" ")}
      >
        <Sidebar
          className="h-full"
          conversations={historyConversations}
          activeConversationId={activeConversation?.id ?? null}
          onCreateNewChat={() => {
            createNewChat();
            setSidebarOpen(false);
          }}
          onDeleteConversation={(conversationId) => {
            deleteConversation(conversationId);
            setSidebarOpen(false);
          }}
          onSelectConversation={(conversationId) => {
            setActiveConversationId(conversationId);
            setSidebarOpen(false);
          }}
        />
      </div>

      <div
        className={[
          "flex h-full w-full min-w-0 flex-col py-3 pl-3 pr-0 transition-[padding] duration-200 sm:py-4 sm:pl-4 sm:pr-0",
          sidebarCollapsed ? "xl:pl-[116px]" : "xl:pl-[400px]",
        ].join(" ")}
      >
        <div className="flex min-h-0 flex-1">
          <div className="flex min-h-0 w-full">
            {hydrated ? (
              <ConversationPanel
                conversation={activeConversation}
                draft={draft}
                isStreaming={isStreaming}
                onDraftChange={setDraft}
                onSubmit={sendMessage}
              />
            ) : (
              <div className="flex h-full min-h-0 flex-1 items-center justify-center rounded-[32px] border border-[var(--border)] bg-[var(--panel)] text-sm text-black/45 shadow-[var(--shadow)]">
                正在加载本地聊天记录...
              </div>
            )}
          </div>
        </div>
      </div>
    </main>
  );
}
