"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

/** The current time, renewed every minute, for labels like "5 min ago". */
export function useNow(every = 60_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), every);
    return () => clearInterval(timer);
  }, [every]);
  return now;
}

/** True for a moment after a time stamp, or after nothing for 0. */
export function useJustNow(since: number, milliseconds = 2500): boolean {
  const [over, setOver] = useState(0);
  useEffect(() => {
    if (!since) return;
    const timer = setTimeout(() => setOver(since), milliseconds);
    return () => clearTimeout(timer);
  }, [since, milliseconds]);
  return since !== 0 && over !== since;
}

/** The value once it has stopped changing for a moment. */
export function useSettled<T>(value: T, milliseconds = 200): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), milliseconds);
    return () => clearTimeout(timer);
  }, [value, milliseconds]);
  return settled;
}

const neverChanges = () => () => undefined;

/** False in the HTML from the server, and true as soon as the page reacts to what somebody does. */
export function useIsReady(): boolean {
  return useSyncExternalStore(
    neverChanges,
    () => true,
    () => false,
  );
}

export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (changed) => {
      const media = window.matchMedia(query);
      media.addEventListener("change", changed);
      return () => media.removeEventListener("change", changed);
    },
    () => window.matchMedia(query).matches,
    () => false,
  );
}
