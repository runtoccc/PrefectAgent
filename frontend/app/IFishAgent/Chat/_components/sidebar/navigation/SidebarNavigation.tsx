"use client";

import { ChevronDown, History, SquarePen } from "lucide-react";

type SidebarNavigationProps = {
  collapsed?: boolean;
  onNewChat: () => void;
  historyExpanded: boolean;
  onToggleHistory: () => void;
};

export function SidebarNavigation({
  collapsed = false,
  onNewChat,
  historyExpanded,
  onToggleHistory,
}: SidebarNavigationProps) {
  return (
    <div className={collapsed ? "space-y-2.5" : "space-y-3"}>
      <button
        type="button"
        onClick={onNewChat}
        className={[
          "flex w-full items-center rounded-2xl bg-white py-3.5 text-left text-[16px] font-medium text-black transition hover:bg-black/4",
          collapsed ? "min-h-[60px] justify-center px-0" : "gap-3 px-4",
        ].join(" ")}
      >
        <SquarePen className={collapsed ? "h-7 w-7" : "h-5 w-5"} />
        {!collapsed ? <span>新聊天</span> : null}
      </button>

      <button
        type="button"
        onClick={onToggleHistory}
        className={[
          "flex w-full items-center rounded-2xl bg-white py-3.5 text-[16px] text-black/72 transition hover:bg-black/4",
          collapsed ? "min-h-[60px] justify-center px-0" : "justify-between px-4",
        ].join(" ")}
        aria-label={historyExpanded ? "收起历史聊天" : "展开历史聊天"}
      >
        {collapsed ? <History className="h-7 w-7 text-black/65" /> : <span>历史聊天</span>}
        {!collapsed ? (
          <ChevronDown className={["h-5 w-5 text-black/45 transition", historyExpanded ? "rotate-180" : ""].join(" ")} />
        ) : null}
      </button>
    </div>
  );
}
