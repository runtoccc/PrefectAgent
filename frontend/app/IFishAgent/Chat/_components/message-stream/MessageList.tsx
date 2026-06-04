"use client";

import { memo, useEffect, useMemo, useState } from "react";
import { Bot, CheckCircle2, ChevronDown, CircleAlert, Sparkles } from "lucide-react";

import { MarkdownRenderer } from "@/app/IFishAgent/Chat/_components/message-stream/MarkdownRenderer";
import { cn } from "@/app/IFishAgent/shared/ui/cn";
import type { ChatMessage, ChatNodeToolLog } from "@/app/IFishAgent/types/chat/chat";

type MessageListProps = {
  messages: ChatMessage[];
  getMessageAnchorId?: (message: ChatMessage) => string | null;
};

function stringifyPayload(payload: unknown) {
  if (payload === null || payload === undefined) {
    return "null";
  }

  if (typeof payload === "string") {
    return payload;
  }

  try {
    return JSON.stringify(payload, null, 2);
  } catch {
    return String(payload);
  }
}

const hiddenNodeNames = new Set([
  "dispatch_retrievals",
  "join_retrievals",
  "normalize_evidence",
  "kg_evidence_assembler",
]);
const answerSourceNodeNames = new Set(["kg_finalize", "general_qa"]);
const nodeDisplayNameMap: Record<string, string> = {
  classify_request: "Classify Request",
  general_qa: "Generating Answer",
  compress_context: "Compressing Context",
  run_kg_subgraph: "KG Subgraph",
  kg_react_thinker: "KG ReAct Thinker",
  kg_tool_executor: "KG Tool Executor",
  kg_tool_error_handler: "KG Tool Error Handler",
  kg_context_compressor: "KG Context Compressor",
  kg_evidence_assembler: "Assembling Evidence",
  kg_finalize: "Finalizing Answer",
  kg_react_memory_summarizer: "KG Memory Summarizer",
  normalize_evidence: "Normalizing Evidence",
  dispatch_retrievals: "Dispatching Retrievals",
  join_retrievals: "Joining Retrievals",
};
type NodeThoughtMessage = Extract<ChatMessage, { kind: "node" }>;
type RenderBlock =
  | {
      type: "message";
      message: Exclude<ChatMessage, NodeThoughtMessage>;
    }
  | {
      type: "thought";
      id: string;
      messages: NodeThoughtMessage[];
    };

function hasVisibleValue(value: unknown) {
  if (value === null || value === undefined) {
    return false;
  }

  if (typeof value === "string") {
    return value.trim().length > 0;
  }

  if (Array.isArray(value)) {
    return value.length > 0;
  }

  if (typeof value === "object") {
    return Object.keys(value as Record<string, unknown>).length > 0;
  }

  return true;
}

function shouldHideNodeMessage(message: Extract<ChatMessage, { kind: "node" }>) {
  if (hiddenNodeNames.has(message.nodeName)) {
    return true;
  }

  if (message.nodeName !== "compress_context") {
    return false;
  }

  return !message.tools.length && !hasVisibleValue(message.reasoning) && !hasVisibleValue(message.content) && !hasVisibleValue(message.summary);
}

function isNodeThoughtMessage(message: ChatMessage): message is NodeThoughtMessage {
  return message.kind === "node";
}

function isThoughtMessageRunning(message: NodeThoughtMessage) {
  return message.state === "running" || message.status === "streaming";
}

function startCase(value: string) {
  return value
    .split(/[_\s-]+/)
    .filter(Boolean)
    .map((segment) => segment.charAt(0).toUpperCase() + segment.slice(1))
    .join(" ");
}

function getNodeDisplayName(nodeName: string) {
  return nodeDisplayNameMap[nodeName] ?? startCase(nodeName);
}

function getToolDisplayName(toolName: string | null | undefined) {
  if (!toolName) {
    return "Unnamed Tool";
  }

  return startCase(toolName);
}

function getCurrentNodeTool(message: Extract<ChatMessage, { kind: "node" }>) {
  return [...message.tools].reverse().find((tool) => tool.state === "running") ?? [...message.tools].reverse()[0] ?? null;
}

function getThoughtStepLabel(message: NodeThoughtMessage) {
  const currentTool = getCurrentNodeTool(message);
  return currentTool?.name
    ? `${getNodeDisplayName(message.nodeName)} · ${getToolDisplayName(currentTool.name)}`
    : getNodeDisplayName(message.nodeName);
}

function getMergedNodeNarrative(message: NodeThoughtMessage) {
  if (answerSourceNodeNames.has(message.nodeName)) {
    return message.reasoning?.trim() ? message.reasoning : null;
  }

  const sections = [message.reasoning, message.content]
    .map((value) => (typeof value === "string" ? value.trim() : ""))
    .filter(Boolean);

  return sections.length ? sections.join("\n\n") : null;
}

function getThoughtDurationLabel(messages: NodeThoughtMessage[], currentTimeMs: number) {
  const timestamps = messages
    .flatMap((message) => [message.createdAt, message.endedAt])
    .filter((value): value is string => Boolean(value))
    .map((value) => Date.parse(value))
    .filter((value) => Number.isFinite(value));

  if (!timestamps.length) {
    return null;
  }

  const startedAt = Math.min(...timestamps);
  const activeMessages = messages.some(isThoughtMessageRunning);
  const endedAt = activeMessages ? currentTimeMs : Math.max(...timestamps);
  const durationMs = Math.max(endedAt - startedAt, 0);

  return `${(durationMs / 1000).toFixed(2)}s`;
}

function buildRenderBlocks(messages: ChatMessage[]): RenderBlock[] {
  const blocks: RenderBlock[] = [];
  const thoughtBlockIndexByRound = new Map<string, number>();

  const createThoughtBlock = (thoughtMessages: NodeThoughtMessage[]): RenderBlock => ({
    type: "thought",
    id: thoughtMessages[0].id,
    messages: thoughtMessages,
  });

  messages.forEach((message) => {
    if (message.kind === "event" && message.eventType === "done") {
      return;
    }

    if (message.kind === "compression") {
      return;
    }

    if (isNodeThoughtMessage(message)) {
      const thoughtRoundKey = message.userRound !== null && message.userRound !== undefined ? `round-${message.userRound}` : `node-${message.nodeRunId}`;
      const existingThoughtBlockIndex = thoughtBlockIndexByRound.get(thoughtRoundKey);

      if (existingThoughtBlockIndex === undefined) {
        blocks.push(createThoughtBlock([message]));
        thoughtBlockIndexByRound.set(thoughtRoundKey, blocks.length - 1);
        return;
      }

      const existingThoughtBlock = blocks[existingThoughtBlockIndex];

      if (existingThoughtBlock?.type === "thought") {
        blocks[existingThoughtBlockIndex] = createThoughtBlock([...existingThoughtBlock.messages, message]);
      }

      return;
    }

    blocks.push({
      type: "message",
      message,
    });
  });

  return blocks;
}

function ThoughtBodyBlock({
  value,
  scrollable = false,
}: {
  value: unknown;
  scrollable?: boolean;
}) {
  if (!hasVisibleValue(value)) {
    return null;
  }

  return (
    <div
      className={cn(
        "rounded-[16px] border border-transparent bg-[#fbfbfc] px-4 py-[14px] transition-colors hover:border-black/[0.08]",
        scrollable && "max-h-56 overflow-auto bg-white scrollbar-thin hover:border-black/[0.1]",
      )}
    >
      <pre className="whitespace-pre-wrap break-words font-sans text-[16px] leading-[1.95] text-black/68">
        {typeof value === "string" ? value : stringifyPayload(value)}
      </pre>
    </div>
  );
}

function NodeToolEntry({ tool }: { tool: ChatNodeToolLog }) {
  return (
    <div className="rounded-[18px] border border-transparent bg-white px-4 py-3 transition-colors hover:border-black/[0.08]">
      <p className="truncate text-[17px] font-semibold leading-7 text-black">{getToolDisplayName(tool.name)}</p>
      <div className="mt-3">
        {hasVisibleValue(tool.output) ? (
          <ThoughtBodyBlock value={tool.output} scrollable />
        ) : tool.state === "running" ? (
          <ThoughtBodyBlock value="Waiting for output..." scrollable />
        ) : null}
      </div>
    </div>
  );
}

function NodeThoughtEntry({
  message,
  isActive,
}: {
  message: NodeThoughtMessage;
  isActive: boolean;
}) {
  const [isExpanded, setIsExpanded] = useState(isActive);
  const mergedNarrative = getMergedNodeNarrative(message);
  const hasBody =
    message.tools.length > 0 ||
    hasVisibleValue(mergedNarrative) ||
    hasVisibleValue(message.summary);

  useEffect(() => {
    setIsExpanded(isActive);
  }, [isActive]);

  return (
    <section className="relative pl-6">
      <span
        className={cn(
          "absolute left-0 top-3 h-3 w-3 rounded-full border border-white",
          message.state === "running" ? "bg-[var(--accent)] shadow-[0_0_0_5px_rgba(45,121,243,0.12)]" : "bg-black/20",
        )}
      />
      <div className="border-l border-black/8 pl-5">
        <div className="group">
          <button
            type="button"
            onClick={() => setIsExpanded((value) => !value)}
            className="flex w-full cursor-pointer items-center justify-between gap-3 py-0.5 text-left transition-colors"
            aria-expanded={isExpanded}
          >
            <h3 className="text-[20px] font-semibold leading-8 text-black/94 transition-colors group-hover:text-black/78">
              {getNodeDisplayName(message.nodeName)}
            </h3>
            <ChevronDown
              className={cn(
                "h-4 w-4 shrink-0 text-black/28 transition duration-200 group-hover:text-black/48",
                isExpanded ? "rotate-180" : "",
              )}
            />
          </button>
          {hasBody && isExpanded ? (
            <div className="mt-4 space-y-4">
              {hasVisibleValue(mergedNarrative) ? <ThoughtBodyBlock value={mergedNarrative} /> : null}
              {hasVisibleValue(message.summary) ? <ThoughtBodyBlock value={message.summary} /> : null}
              {message.tools.length ? (
                <div className="space-y-3">
                  {message.tools.map((tool, index) => (
                    <NodeToolEntry
                      key={tool.toolCallId ?? `${message.nodeRunId}-${tool.name ?? "tool"}-${index}`}
                      tool={tool}
                    />
                  ))}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}

function ThoughtTrace({ messages }: { messages: NodeThoughtMessage[] }) {
  const isRunning = messages.some(isThoughtMessageRunning);
  const currentMessage = [...messages].reverse().find(isThoughtMessageRunning) ?? messages[messages.length - 1];
  const currentStep = getThoughtStepLabel(currentMessage);
  const summaryTitle = isRunning ? currentStep : "Complete";
  const activeNodeRunId = isRunning ? currentMessage.nodeRunId : null;
  const [isTraceOpen, setIsTraceOpen] = useState(isRunning);
  const [currentTimeMs, setCurrentTimeMs] = useState(() => Date.now());

  const durationLabel = getThoughtDurationLabel(messages, currentTimeMs);

  useEffect(() => {
    if (isRunning) {
      setIsTraceOpen(true);
      return;
    }

    setIsTraceOpen(false);
  }, [isRunning, activeNodeRunId]);

  useEffect(() => {
    if (!isRunning) {
      setCurrentTimeMs(Date.now());
      return;
    }

    setCurrentTimeMs(Date.now());

    const timer = window.setInterval(() => {
      setCurrentTimeMs(Date.now());
    }, 100);

    return () => window.clearInterval(timer);
  }, [isRunning, activeNodeRunId]);

  return (
    <div className="group relative w-full pb-4">
      <details
        open={isTraceOpen}
        className="relative w-full rounded-[24px] border border-transparent bg-[#fcfcfc] px-5 py-5 text-black shadow-[0_6px_18px_rgba(15,23,42,0.025)] transition hover:border-black/10"
      >
        <summary
          className="relative list-none cursor-pointer [&::-webkit-details-marker]:hidden"
          onClick={(event) => {
            event.preventDefault();
            setIsTraceOpen((value) => !value);
          }}
        >
          <div className="flex items-center justify-between gap-4">
            <div className="flex min-w-0 flex-1 items-center gap-4">
              <div className="thought-trace__status">
                <span className={cn("chaotic-orbit thought-trace__loader", !isRunning && "is-frozen")} aria-hidden="true" />
                {isRunning ? <span className="thought-trace__status-label">Thinking</span> : null}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-[19px] font-semibold leading-7 text-black/84">{summaryTitle}</p>
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-3">
              <div className="thought-trace__action">
                <span>View Trace</span>
                <ChevronDown className={cn("h-4 w-4 transition", isTraceOpen ? "rotate-180" : "")} />
              </div>
            </div>
          </div>
        </summary>

        <div className={cn("mt-4 border-t border-black/6 pt-5", !isTraceOpen && "hidden")}>
          <div className="space-y-6">
            {messages.map((message) => (
              <NodeThoughtEntry key={message.id} message={message} isActive={message.nodeRunId === activeNodeRunId} />
            ))}
          </div>
        </div>
      </details>
      {durationLabel ? (
        <span className="pointer-events-none absolute bottom-0 left-7 z-[1] inline-flex translate-y-1/2 items-center bg-[rgb(245,245,245)] px-3 text-[16px] font-medium leading-none text-black/52 opacity-0 transition duration-200 group-hover:opacity-100">
          {durationLabel}
        </span>
      ) : null}
    </div>
  );
}

function MessageListComponent({ messages, getMessageAnchorId }: MessageListProps) {
  const visibleMessages = useMemo(
    () => messages.filter((message) => (message.kind === "node" ? !shouldHideNodeMessage(message) : true)),
    [messages],
  );
  const renderBlocks = useMemo(() => buildRenderBlocks(visibleMessages), [visibleMessages]);

  return (
    <div className="space-y-[18px]">
      {renderBlocks.map((block) => (
        <div
          key={block.type === "thought" ? block.id : block.message.id}
          id={block.type === "message" ? getMessageAnchorId?.(block.message) ?? undefined : undefined}
          className={cn("flex w-full", block.type === "message" && block.message.kind === "user" ? "justify-end" : "justify-start")}
        >
            {block.type === "thought" ? <ThoughtTrace messages={block.messages} /> : null}
            {block.type === "message" && block.message.kind === "user" ? (
              <div className="max-w-[min(100%,56rem)] rounded-[24px] bg-[#f1f1f1] px-5 py-4 text-black">
                <p className="whitespace-pre-wrap text-[21px] leading-8 text-black/88">{block.message.content}</p>
              </div>
            ) : null}
            {block.type === "message" ? (
              <>
            {block.message.kind === "assistant" ? (
              <div className="group w-full min-w-0 rounded-[24px] border border-transparent bg-white px-5 py-[14px] text-black transition hover:border-black/15">
                <div className="mb-4 flex items-center gap-3.5 text-[18px] font-medium text-black/56">
                  <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#f3f4f6] text-black/55">
                    <Bot className="h-[22px] w-[22px]" />
                  </div>
                  <span>Answer</span>
                </div>
                <MarkdownRenderer content={block.message.content} />

                {block.message.status === "streaming" ? (
                  <div className="mt-4 inline-flex items-center gap-2 text-xs text-black/45">
                    <span className="h-2 w-2 animate-pulse rounded-full bg-[var(--accent)]" />
                    Generating
                  </div>
                ) : null}
              </div>
            ) : null}

            {block.message.kind === "reasoning" ? (
              <details className="group w-full rounded-[24px] border border-transparent bg-white text-black transition hover:border-black/15">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-[24px] px-5 py-3.5 [&::-webkit-details-marker]:hidden">
                  <div className="flex min-w-0 items-center gap-3.5">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#f3f4f6] text-[#2563eb]">
                      <Sparkles className="h-[22px] w-[22px]" />
                    </div>
                    <div className="min-w-0">
                      <p className="text-[18px] font-medium leading-6 text-black">
                        {block.message.status === "streaming" ? "Reasoning" : "Completed reasoning"}
                      </p>
                    </div>
                  </div>
                  <ChevronDown className="h-5 w-5 shrink-0 self-center text-black/35 transition group-open:rotate-180" />
                </summary>
                <div className="border-t border-black/6 px-5 pb-4 pt-4">
                  <p className="whitespace-pre-wrap text-[16px] leading-8 text-black/75">{block.message.content}</p>
                </div>
              </details>
            ) : null}

            {block.message.kind === "tool" ? (
              <details className="group w-full rounded-[24px] border border-transparent bg-white text-black transition hover:border-black/15">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-[24px] px-5 py-3.5 [&::-webkit-details-marker]:hidden">
                  <div className="flex min-w-0 items-center gap-3.5">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#f3f4f6] text-[#2f7d4b]">
                      <Sparkles className="h-[22px] w-[22px]" />
                    </div>
                    <div className="min-w-0">
                      <p className="text-[18px] font-medium leading-6 text-black">
                        {block.message.state === "running" ? "Tool calling" : "Tool completed"}
                      </p>
                    </div>
                  </div>
                  <ChevronDown className="h-5 w-5 shrink-0 self-center text-black/35 transition group-open:rotate-180" />
                </summary>
                <div className="space-y-3 border-t border-black/6 px-5 pb-4 pt-4">
                  <ThoughtBodyBlock value={block.message.name ?? "unnamed_tool"} />
                  <ThoughtBodyBlock value={block.message.input} />
                  <ThoughtBodyBlock
                    value={block.message.output !== undefined ? block.message.output : "Waiting for output..."}
                    scrollable
                  />
                </div>
              </details>
            ) : null}

            {block.message.kind === "compression" ? (
              <details className="group w-full rounded-[24px] border border-transparent bg-white text-black transition hover:border-black/15">
                <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-[24px] px-5 py-3.5 [&::-webkit-details-marker]:hidden">
                  <div className="flex min-w-0 items-center gap-3.5">
                    <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#f3f4f6] text-[#7c3aed]">
                      <Sparkles className="h-[22px] w-[22px]" />
                    </div>
                    <div className="min-w-0">
                      <p className="text-[18px] font-medium leading-6 text-black">
                        {block.message.state === "running" ? "Compressing context" : "Compression completed"}
                      </p>
                    </div>
                  </div>
                  <ChevronDown className="h-5 w-5 shrink-0 self-center text-black/35 transition group-open:rotate-180" />
                </summary>
                <div className="space-y-3 border-t border-black/6 px-5 pb-4 pt-4">
                  <ThoughtBodyBlock value={block.message.reason ?? ""} />
                  <ThoughtBodyBlock value={block.message.content ?? ""} />
                </div>
              </details>
            ) : null}

            {block.message.kind === "error" ? (
              <div className="w-full border-l-2 border-[#efb7b7] bg-[#fff9f9] px-5 py-4 text-[#a12626]">
                <div className="mb-2.5 flex items-center gap-2.5 text-[14px] uppercase tracking-[0.18em] text-[#b84a4a]">
                  <CircleAlert className="h-[18px] w-[18px]" />
                  error
                </div>
                <p className="text-[20px] leading-8">{block.message.message}</p>
                {block.message.errorType ? <p className="mt-2 text-[18px] text-[#b84a4a]/80">{block.message.errorType}</p> : null}
              </div>
            ) : null}

            {block.message.kind === "event" ? (
              <div className="max-w-[min(100%,56rem)] px-1 py-1 text-sm text-black/55">
                <div className="inline-flex items-center gap-2 rounded-full bg-white px-2 py-1">
                  <CheckCircle2 className="h-4 w-4 text-[#2d79f3]" />
                  <span className="text-[14px] text-black/58">
                    {block.message.eventType === "done" ? "Completed" : block.message.title}
                  </span>
                </div>
              </div>
            ) : null}
              </>
            ) : null}
        </div>
      ))}
    </div>
  );
}

export const MessageList = memo(MessageListComponent);
