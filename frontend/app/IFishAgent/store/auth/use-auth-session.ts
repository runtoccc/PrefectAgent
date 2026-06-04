"use client";

import { useEffect, useState } from "react";

import { clearAuthSession, loadAuthSession, readSidebarUser, subscribeAuthChange } from "@/app/IFishAgent/lib/auth/auth-storage";
import type { AuthSession } from "@/app/IFishAgent/types/auth/auth";
import type { SidebarUser } from "@/app/IFishAgent/types/user/user";

type AuthSessionState = {
  session: AuthSession | null;
  user: SidebarUser | null;
  logout: () => void;
};

export function useAuthSession(): AuthSessionState {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [user, setUser] = useState<SidebarUser | null>(null);

  useEffect(() => {
    const sync = () => {
      setSession(loadAuthSession());
      setUser(readSidebarUser());
    };

    sync();

    return subscribeAuthChange(sync);
  }, []);

  return {
    session,
    user,
    logout: () => {
      clearAuthSession();
    },
  };
}
