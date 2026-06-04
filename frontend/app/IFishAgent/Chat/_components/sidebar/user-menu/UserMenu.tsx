"use client";

import { AnimatePresence, motion } from "framer-motion";
import { LogOut } from "lucide-react";

type UserMenuProps = {
  open: boolean;
  onLogout: () => void;
};

export function UserMenu({ open, onLogout }: UserMenuProps) {
  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 8 }}
          transition={{ duration: 0.18 }}
          className="absolute bottom-[calc(100%+12px)] left-0 right-0 rounded-2xl border border-[var(--border)] bg-white p-2 shadow-[0_16px_36px_rgba(15,23,42,0.1)]"
        >
          <button
            type="button"
            onClick={onLogout}
            className="flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left text-sm text-black/80 transition hover:bg-black/4"
          >
            <LogOut className="h-4 w-4" />
            <span>退出登录</span>
          </button>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
