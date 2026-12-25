"use client";

import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo } from "react";

import { rememberAddress } from "@/lib/places";

/**
 * The filters of a list live in the address. So the way back leads to the same list, and a
 * link shows a colleague the same thing. An empty value means: not filtered.
 */
export function useFilters<Name extends string>(names: readonly Name[]) {
  const params = useSearchParams();
  // The names are the same every time, only the array around them may be a new one.
  const list = names.join(",");
  const values = useMemo(
    () =>
      Object.fromEntries(list.split(",").map((name) => [name, params.get(name) ?? ""])) as Record<
        Name,
        string
      >,
    [list, params],
  );
  const offset = Math.max(0, Number(params.get("offset")) || 0);
  useEffect(rememberAddress, [params]);

  const set = useCallback((change: Partial<Record<Name | "offset", string>>) => {
    const next = new URLSearchParams(window.location.search);
    // Another filter means another list, which begins at its beginning.
    if (!("offset" in change)) next.delete("offset");
    for (const [name, value] of Object.entries(change)) {
      if (value) next.set(name, String(value));
      else next.delete(name);
    }
    const query = next.toString();
    window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
  }, []);

  const isFiltered = Object.values(values).some(Boolean);
  const goTo = useCallback((to: number) => set({ offset: to ? String(to) : "" } as never), [set]);
  return { values, set, offset, goTo, isFiltered };
}
