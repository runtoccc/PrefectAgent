"use client";

import { memo } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";

import { ConversationHistory } from "@/app/IFishAgent/Chat/_components/sidebar/history/ConversationHistory";
import { SidebarNavigation } from "@/app/IFishAgent/Chat/_components/sidebar/navigation/SidebarNavigation";
import { UserEntry } from "@/app/IFishAgent/Chat/_components/sidebar/user-entry/UserEntry";
import type { ChatConversation } from "@/app/IFishAgent/types/chat/chat";

type SidebarProps = {
  activeConversationId: string | null;
  conversations: ChatConversation[];
  onCreateNewChat: () => void;
  onDeleteConversation: (conversationId: string) => void;
  onSelectConversation: (conversationId: string) => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  className?: string;
};

function SidebarComponent({
  activeConversationId,
  className,
  collapsed = false,
  conversations,
  onCreateNewChat,
  onDeleteConversation,
  onSelectConversation,
  onToggleCollapse,
}: SidebarProps) {
  const [historyExpanded, setHistoryExpanded] = useState(true);

  return (
    <aside
      className={[
        "grid h-full min-h-0 w-full grid-rows-[auto_minmax(0,1fr)_auto] border-r border-[var(--border)] bg-white px-3 py-4",
        className ?? "",
      ].join(" ")}
    >
      <div className="min-h-0">
        <div className="mb-4 flex items-center justify-end">
          {onToggleCollapse ? (
            <button
              type="button"
              onClick={onToggleCollapse}
              className="hidden h-10 w-10 items-center justify-center rounded-full bg-white text-black/65 transition hover:bg-black/5 xl:inline-flex"
              aria-label={collapsed ? "展开侧边栏" : "收起侧边栏"}
            >
              {collapsed ? <ChevronRight className="h-5 w-5" /> : <ChevronLeft className="h-5 w-5" />}
            </button>
          ) : null}
        </div>

        <SidebarNavigation
          collapsed={collapsed}
          onNewChat={onCreateNewChat}
          historyExpanded={historyExpanded}
          onToggleHistory={() => setHistoryExpanded((current) => !current)}
        />
      </div>

      <div className="mt-2 h-full min-h-0 overflow-hidden bg-white">
        {!collapsed && historyExpanded ? (
          <ConversationHistory
            conversations={conversations}
            activeConversationId={activeConversationId}
            collapsed={collapsed}
            onDeleteConversation={onDeleteConversation}
            onSelectConversation={onSelectConversation}
          />
        ) : null}
      </div>

      <div className="mt-4 pt-2">
        <UserEntry collapsed={collapsed} />
      </div>
    </aside>
  );
}

export const Sidebar = memo(SidebarComponent);
