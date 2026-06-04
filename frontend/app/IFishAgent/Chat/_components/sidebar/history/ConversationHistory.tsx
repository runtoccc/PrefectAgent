"use client";

import { memo } from "react";
import { MessageSquareText, Trash2 } from "lucide-react";

import { cn } from "@/app/IFishAgent/shared/ui/cn";
import type { ChatConversation } from "@/app/IFishAgent/types/chat/chat";

type ConversationHistoryProps = {
  conversations: ChatConversation[];
  activeConversationId: string | null;
  collapsed?: boolean;
  onSelectConversation: (conversationId: string) => void;
  onDeleteConversation: (conversationId: string) => void;
};

function ConversationHistoryComponent({
  conversations,
  activeConversationId,
  collapsed = false,
  onDeleteConversation,
  onSelectConversation,
}: ConversationHistoryProps) {
  return (
    <div className="flex h-full min-h-0 flex-1 flex-col">
      <div className="scrollbar-thin flex h-full min-h-0 flex-1 flex-col gap-2 overflow-y-auto pr-1">
        {conversations.map((conversation) => (
          <div
            key={conversation.id}
            className={cn(
              "group flex w-full items-center gap-2 rounded-2xl border border-transparent bg-white transition",
              activeConversationId === conversation.id
                ? "bg-black/6"
                : "hover:bg-black/4",
              collapsed ? "px-0 py-3" : "px-3 py-2.5",
            )}
          >
            {!collapsed ? (
              <>
                <button
                  type="button"
                  onClick={() => onSelectConversation(conversation.id)}
                  className="min-w-0 flex-1 text-left"
                  aria-label={conversation.title}
                >
                  <p className="truncate text-[16px] font-medium text-black">{conversation.title}</p>
                </button>
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    onDeleteConversation(conversation.id);
                  }}
                  className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-black/35 opacity-0 transition hover:bg-black/6 hover:text-black/70 group-hover:opacity-100"
                  aria-label={`删除 ${conversation.title}`}
                >
                  <Trash2 className="h-[18px] w-[18px]" />
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => onSelectConversation(conversation.id)}
                className="flex w-full items-center justify-center text-black/60"
                aria-label={conversation.title}
              >
                <MessageSquareText className="h-4 w-4" />
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export const ConversationHistory = memo(ConversationHistoryComponent);
