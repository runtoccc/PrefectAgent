"use client";

import Link from "next/link";
import { LogIn, UserCircle2 } from "lucide-react";
import { useState } from "react";

import { UserMenu } from "@/app/IFishAgent/Chat/_components/sidebar/user-menu/UserMenu";
import { useAuthSession } from "@/app/IFishAgent/store/auth/use-auth-session";

type UserEntryProps = {
  collapsed?: boolean;
};

export function UserEntry({ collapsed = false }: UserEntryProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const { logout, user } = useAuthSession();

  if (!user) {
    return (
      <Link
        href="/IFishAgent/login"
        className={[
          "flex min-h-[72px] items-center rounded-2xl bg-white py-4 text-[16px] font-medium text-black transition hover:bg-black/4",
          collapsed ? "justify-center px-0" : "justify-between px-4",
        ].join(" ")}
      >
        <span className={["flex items-center", collapsed ? "justify-center" : "gap-3"].join(" ")}>
          <UserCircle2 className="h-6 w-6 text-black/70" />
          {!collapsed ? "登录" : null}
        </span>
        {!collapsed ? <LogIn className="h-5 w-5 text-black/55" /> : null}
      </Link>
    );
  }

  return (
    <div className="relative">
      <UserMenu
        open={menuOpen}
        onLogout={() => {
          fetch("/IFishAgent/api/auth/logout", { method: "POST" }).catch(() => undefined);
          logout();
          setMenuOpen(false);
        }}
      />

      <button
        type="button"
        onClick={() => setMenuOpen((current) => !current)}
        className={[
          "flex min-h-[72px] w-full items-center rounded-2xl bg-white py-4 text-left transition hover:bg-black/4",
          collapsed ? "justify-center px-0" : "gap-4 px-4",
        ].join(" ")}
      >
        <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[var(--accent-soft)] text-[17px] font-semibold text-[var(--accent)]">
          {user.avatarFallback}
        </div>
        {!collapsed ? (
          <div className="min-w-0 flex-1">
            <p className="truncate text-[16px] font-semibold text-black">{user.email}</p>
          </div>
        ) : null}
      </button>
    </div>
  );
}
