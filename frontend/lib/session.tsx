"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { useLanguage } from "@/components/language";
import { api, forgetToken, publicApi, setSignedOutHandler, unwrap } from "@/lib/api-client";
import { onNewsFromOtherTabs, tellOtherTabs } from "@/lib/tabs";
import type { Me, Role } from "@/types";

type Session = {
  me: Me;
  /** Whether the person has this role, or one above it. The server checks it once more for every request. */
  isAtLeast: (role: Role) => boolean;
  signOut: () => Promise<void>;
};

const RANKS: Record<Role, number> = { support: 0, manager: 1, admin: 2 };

const SessionContext = createContext<Session | null>(null);

/** Whoever signs out ends the connections of all tabs. Each of them then hears of it in two ways at once. */
let isLeavingForGood = false;
let isLeaving = false;

/** A full page load on purpose: it also drops everything that was kept in memory. */
function leaveFor(address: string) {
  isLeaving = true;
  forgetToken();
  window.location.assign(address);
}

/** Browsers may keep a page that was left, and show it again as it was when somebody goes back. */
function onReturn(event: PageTransitionEvent) {
  if (event.persisted && isLeaving) window.location.reload();
}

/** The session is over, but the person is probably still there: signing in leads back to the same place. */
function askToSignInAgain() {
  if (isLeavingForGood) return;
  const here = window.location.pathname + window.location.search;
  leaveFor(here === "/" || here.startsWith("/login") ? "/login" : `/login?next=${encodeURIComponent(here)}`);
}

/** The next person must not find anything of the last one, not even the page they were on. */
function leaveForGood(address: string) {
  isLeavingForGood = true;
  sessionStorage.clear();
  document.documentElement.style.visibility = "hidden";
  leaveFor(address);
}

export function SessionProvider({
  children,
  fallback,
  failed,
}: {
  children: ReactNode;
  fallback: ReactNode;
  failed: (error: unknown, retry: () => void) => ReactNode;
}) {
  const queries = useQueryClient();
  const session = useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/api/v1/auth/me")),
    staleTime: 5 * 60_000,
  });
  const me = session.data;
  const userId = me?.user.id;

  // The language belongs to the person. This device may still have another one.
  const { language, change } = useLanguage();
  const wanted = me?.preferences.language ?? language;
  useEffect(() => {
    if (wanted !== language) change(wanted);
  }, [wanted, language, change]);
  // Only the first page waits for it. Later on, nothing may disappear that somebody is working on.
  const [isReady, setIsReady] = useState(false);
  if (me && wanted === language && !isReady) setIsReady(true);

  useEffect(() => {
    setSignedOutHandler((why) => (why === "ended" ? askToSignInAgain() : leaveForGood("/")));
    const stopListening = onNewsFromOtherTabs((news) => {
      if (news.type === "signed-out") leaveForGood("/login");
      // The same person once more is no news.
      else if (userId && news.userId !== userId) leaveForGood("/");
    });
    window.addEventListener("pageshow", onReturn);
    return () => {
      setSignedOutHandler(null);
      stopListening();
      window.removeEventListener("pageshow", onReturn);
    };
  }, [userId]);

  const signOut = useCallback(async () => {
    // Without the backend the cookie survives, so do not pretend that it worked.
    await unwrap(publicApi.POST("/api/v1/auth/logout"));
    queries.clear();
    tellOtherTabs({ type: "signed-out" });
    leaveForGood("/login");
  }, [queries]);

  const value = useMemo<Session | null>(
    () => (me ? { me, isAtLeast: (role) => RANKS[me.user.role] >= RANKS[role], signOut } : null),
    [me, signOut],
  );
  if (value && isReady) return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
  if (session.isError) return failed(session.error, () => void session.refetch());
  return fallback;
}

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs a SessionProvider above it");
  return session;
}

/** After a change of one's own name or preferences: the new state, without asking again. */
export function useKeepInSession() {
  const queries = useQueryClient();
  return useCallback((me: Me) => queries.setQueryData<Me>(["me"], me), [queries]);
}
