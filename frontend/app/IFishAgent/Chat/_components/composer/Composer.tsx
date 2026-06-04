"use client";

import { ArrowUpRight } from "lucide-react";
import { useEffect, useRef } from "react";

import { cn } from "@/app/IFishAgent/shared/ui/cn";

type ComposerProps = {
  draft: string;
  disabled?: boolean;
  onChange: (value: string) => void;
  onSubmit: () => void;
};

export function Composer({ draft, disabled = false, onChange, onSubmit }: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const canSubmit = !disabled && draft.trim().length > 0;
  const hasValue = draft.trim().length > 0;

  useEffect(() => {
    const textarea = textareaRef.current;

    if (!textarea) {
      return;
    }

    textarea.style.height = "0px";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 220)}px`;
  }, [draft]);

  return (
    <div>
      <div className="rounded-[28px] border border-black/10 bg-white px-5 py-3 shadow-[0_8px_24px_rgba(15,23,42,0.05)]">
        <div className="relative">
          <textarea
            ref={textareaRef}
            rows={1}
            value={draft}
            spellCheck={false}
            autoCorrect="off"
            autoCapitalize="off"
            autoComplete="off"
            data-gramm="false"
            onChange={(event) => onChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                onSubmit();
              }
            }}
            placeholder="Ask anything about aquaculture - I'm here to help!"
            className="max-h-[220px] min-h-[52px] w-full resize-none bg-transparent px-1 py-2 pr-14 text-[20px] leading-7 text-black outline-none placeholder:text-[18px] placeholder:font-medium placeholder:text-[#98a2b3]"
          />

          <button
            type="button"
            onClick={onSubmit}
            disabled={!canSubmit}
            aria-label="Send message"
            className={cn(
              "absolute right-0 top-1/2 flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full text-white transition",
              disabled
                ? "cursor-not-allowed bg-[#cfd5dd]"
                : hasValue
                  ? "bg-[#2d79f3] hover:bg-[#1f6feb]"
                  : "cursor-not-allowed bg-[#e4e8ee]",
            )}
          >
            <ArrowUpRight className="h-[18px] w-[18px]" />
          </button>
        </div>
      </div>

      <div className="mt-2 text-center text-[17px] leading-6 text-black/42">
        IFishAgent can make mistakes. Please verify important business information.
      </div>
    </div>
  );
}
