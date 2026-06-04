"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { Composer } from "@/app/IFishAgent/Chat/_components/composer/Composer";
import { MessageList } from "@/app/IFishAgent/Chat/_components/message-stream/MessageList";
import { cn } from "@/app/IFishAgent/shared/ui/cn";
import type { ChatMessage } from "@/app/IFishAgent/types/chat/chat";
import type { ChatConversation } from "@/app/IFishAgent/types/chat/chat";

type ConversationPanelProps = {
  conversation: ChatConversation | null;
  draft: string;
  isStreaming: boolean;
  onDraftChange: (value: string) => void;
  onSubmit: () => void;
};

type UserMessage = {
  id: string;
  kind: "user";
  content: string;
  createdAt: string;
  status?: "streaming" | "done";
};

function isUserMessage(message: ChatMessage): message is UserMessage {
  return message.kind === "user";
}

export function ConversationPanel({
  conversation,
  draft,
  isStreaming,
  onDraftChange,
  onSubmit,
}: ConversationPanelProps) {
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const bottomAnchorRef = useRef<HTMLDivElement | null>(null);
  const shouldAutoScrollRef = useRef(true);
  const lastScrollTopRef = useRef(0);
  const hasMessages = Boolean(conversation?.messages.length);
  const [activeQuestionAnchorId, setActiveQuestionAnchorId] = useState<string | null>(null);

  const questionItems = useMemo(
    () =>
      (conversation?.messages ?? [])
        .filter(isUserMessage)
        .map((message, index) => ({
          id: message.id,
          anchorId: `question-anchor-${message.id}`,
          label: message.content.trim().replace(/\s+/g, " ") || `Question ${index + 1}`,
        })),
    [conversation?.messages],
  );

  const updateActiveQuestion = useCallback(() => {
    const container = scrollContainerRef.current;

    if (!container || !questionItems.length) {
      setActiveQuestionAnchorId(null);
      return;
    }

    const containerRect = container.getBoundingClientRect();
    const targetY = containerRect.top + Math.min(container.clientHeight * 0.28, 240);

    let nextActiveAnchorId = questionItems[0].anchorId;
    let smallestDistance = Number.POSITIVE_INFINITY;

    questionItems.forEach((item) => {
      const element = container.querySelector<HTMLElement>(`#${CSS.escape(item.anchorId)}`);

      if (!element) {
        return;
      }

      const distance = Math.abs(element.getBoundingClientRect().top - targetY);
      if (distance < smallestDistance) {
        smallestDistance = distance;
        nextActiveAnchorId = item.anchorId;
      }
    });

    setActiveQuestionAnchorId(nextActiveAnchorId);
  }, [questionItems]);

  const updateAutoScrollState = useCallback(() => {
    const container = scrollContainerRef.current;

    if (!container) {
      return;
    }

    const distanceToBottom = container.scrollHeight - container.scrollTop - container.clientHeight;
    const isMovingUp = container.scrollTop < lastScrollTopRef.current;
    lastScrollTopRef.current = container.scrollTop;

    if (isStreaming) {
      if (isMovingUp && distanceToBottom > 120) {
        shouldAutoScrollRef.current = false;
      } else if (distanceToBottom < 220) {
        shouldAutoScrollRef.current = true;
      }
    } else {
      shouldAutoScrollRef.current = distanceToBottom < 120;
    }

    updateActiveQuestion();
  }, [isStreaming, updateActiveQuestion]);

  const scrollToBottom = useCallback(
    (behavior: ScrollBehavior) => {
      const container = scrollContainerRef.current;
      const bottomAnchor = bottomAnchorRef.current;

      if (!container || !shouldAutoScrollRef.current) {
        return;
      }

      if (behavior === "auto") {
        container.scrollTop = container.scrollHeight;
      } else {
        bottomAnchor?.scrollIntoView({ block: "end", behavior });
      }

      container.scrollTo({
        top: container.scrollHeight,
        behavior: "auto",
      });
    },
    [],
  );

  useLayoutEffect(() => {
    if (!conversation?.messages.length) {
      return;
    }

    scrollToBottom(isStreaming ? "auto" : "smooth");
  }, [conversation?.messages, isStreaming, scrollToBottom]);

  useEffect(() => {
    if (isStreaming) {
      shouldAutoScrollRef.current = true;
    }
  }, [isStreaming]);

  useEffect(() => {
    const container = scrollContainerRef.current;
    const content = contentRef.current;

    if (!container || !content || typeof ResizeObserver === "undefined") {
      return;
    }

    let rafId = 0;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(rafId);
      rafId = window.requestAnimationFrame(() => {
        scrollToBottom(isStreaming ? "auto" : "smooth");
        updateActiveQuestion();
      });
    });

    observer.observe(content);

    return () => {
      cancelAnimationFrame(rafId);
      observer.disconnect();
    };
  }, [isStreaming, scrollToBottom, updateActiveQuestion]);

  useEffect(() => {
    updateActiveQuestion();
  }, [questionItems, updateActiveQuestion]);

  const getMessageAnchorId = useCallback(
    (message: ChatMessage) => (message.kind === "user" ? `question-anchor-${message.id}` : null),
    [],
  );

  const handleJumpToQuestion = useCallback((anchorId: string) => {
    const container = scrollContainerRef.current;

    if (!container) {
      return;
    }

    const element = container.querySelector<HTMLElement>(`#${CSS.escape(anchorId)}`);
    if (!element) {
      return;
    }

    container.scrollTo({
      top: Math.max(element.offsetTop - 32, 0),
      behavior: "smooth",
    });

    setActiveQuestionAnchorId(anchorId);
  }, []);

  if (!hasMessages) {
    return (
      <section className="flex h-full min-h-0 flex-1 flex-col bg-white">
        <div className="flex min-h-0 flex-1 items-center justify-center px-6 py-10 sm:px-8">
          <div className="mx-auto flex w-full max-w-[1320px] flex-col items-center">
            <div className="mb-8 text-center">
              <h1 className="text-[36px] font-semibold tracking-[-0.02em] text-black/92">Welcome to IFishAgent</h1>
            </div>
            <div className="w-full">
              <Composer draft={draft} onChange={onDraftChange} onSubmit={onSubmit} disabled={isStreaming} />
            </div>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="relative grid h-full min-h-0 flex-1 grid-rows-[minmax(0,1fr)_auto] bg-white">
      <div ref={scrollContainerRef} onScroll={updateAutoScrollState} className="scrollbar-thin min-h-0 overflow-y-auto">
        <div className="w-full px-6 pb-4 pt-12 sm:px-8 sm:pt-14">
          <div ref={contentRef} className="mx-auto w-full max-w-[1320px]">
            {conversation ? <MessageList messages={conversation.messages} getMessageAnchorId={getMessageAnchorId} /> : null}
            <div ref={bottomAnchorRef} className="h-px w-full" aria-hidden="true" />
          </div>
        </div>
      </div>

      {questionItems.length >= 2 ? (
        <div className="pointer-events-none absolute inset-y-0 right-3 hidden sm:right-5 lg:flex">
          <div className="pointer-events-auto relative flex h-full w-16 items-center justify-center py-6">
            <div className="absolute left-1/2 top-0 bottom-0 w-px -translate-x-1/2 bg-black/7" />
            <div className="relative flex h-full w-full flex-col items-center justify-between">
              {questionItems.map((item) => {
                const isActive = item.anchorId === activeQuestionAnchorId;

                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleJumpToQuestion(item.anchorId)}
                    className="group/rail relative flex h-6 w-6 items-center justify-center"
                    aria-label={item.label}
                  >
                    <span
                      className={cn(
                        "block rounded-full bg-black/14 transition-all duration-200",
                        isActive ? "h-3.5 w-3.5 bg-[#7b8794]" : "h-2.5 w-2.5 group-hover/rail:h-3 group-hover/rail:w-3 group-hover/rail:bg-black/28",
                      )}
                    />
                    <span className="pointer-events-none absolute right-full top-1/2 mr-4 w-[280px] -translate-y-1/2 rounded-2xl border border-black/8 bg-white px-4 py-3 text-left text-[15px] leading-6 text-black/76 opacity-0 shadow-[0_12px_32px_rgba(15,23,42,0.1)] transition duration-200 group-hover/rail:opacity-100">
                      {item.label}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      ) : null}

      <div className="bg-white px-6 pb-2 pt-2 sm:px-8 sm:pb-3">
        <div className="mx-auto w-full max-w-[1320px]">
          <Composer draft={draft} onChange={onDraftChange} onSubmit={onSubmit} disabled={isStreaming} />
        </div>
      </div>
    </section>
  );
}
