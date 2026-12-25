"use client";

import { useCallback, useSyncExternalStore } from "react";

const listeners = new Set<() => void>();

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    // Some privacy settings forbid it. Then it is forgotten when the page closes.
    return null;
  }
}

/** Something small that this browser remembers. */
export function useStored(key: string) {
  const value = useSyncExternalStore(
    (changed) => {
      listeners.add(changed);
      return () => void listeners.delete(changed);
    },
    () => read(key),
    () => null,
  );
  const store = useCallback(
    (next: string | null) => {
      try {
        if (next) localStorage.setItem(key, next);
        else localStorage.removeItem(key);
      } catch {
        // As above.
      }
      listeners.forEach((changed) => changed());
    },
    [key],
  );
  return [value, store] as const;
}
