"use client";

import { usePathname } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";

import { isFocusLost } from "@/lib/focus";

/*
 * The way back to a list. It looks as it did when somebody opened one of its entries: with the same
 * filters, and at the same place. Browsers remember the place only if the whole window scrolls, and
 * here it is only the part beside the navigation. All of this is forgotten when the tab is loaded anew.
 */

/** The last address of every list, with its filters, by its path. */
const addresses = new Map<string, string>();
/** How far down somebody was, by address. */
const positions = new Map<string, number>();
/** The page that is shown, and the one that was shown before it. */
let shown = { now: "", before: "" };
/** Where somebody is going back to, and what they are leaving. */
let returning: Way | null = null;
let stopRestoring: () => void = () => undefined;

type Way = { to: string; from: string };

const here = () => window.location.pathname + window.location.search;
const pathOf = (address: string) => address.split("?")[0]!;
const contentOf = () => document.getElementById("content");

export function rememberAddress() {
  addresses.set(window.location.pathname, here());
}

const neverChanges = () => () => undefined;

/** The address of a list as somebody has left it. */
export function useLastAddress(list: string): string {
  return useSyncExternalStore(
    neverChanges,
    () => addresses.get(list) ?? list,
    () => list,
  );
}

export function goBackTo(address: string) {
  returning = { to: address, from: window.location.pathname };
}

/** The keys of the browser. React may have drawn the other page by now, or is about to do it. */
function onKeysOfTheBrowser() {
  const isDrawn = shown.now === window.location.pathname;
  const way = { to: here(), from: isDrawn ? shown.before : shown.now };
  if (isDrawn) restore(way);
  else returning = way;
}

/** For the frame around all pages. */
export function usePlaces() {
  const pathname = usePathname();

  useEffect(() => {
    const content = contentOf();
    if (!content) return;
    const look = () => void positions.set(here(), content.scrollTop);
    content.addEventListener("scroll", look, { passive: true });
    // Another filter is another address, even if nobody has scrolled since. A click may lead away from here.
    content.addEventListener("click", look, { capture: true });
    window.addEventListener("popstate", onKeysOfTheBrowser);
    return () => {
      content.removeEventListener("scroll", look);
      content.removeEventListener("click", look, { capture: true });
      window.removeEventListener("popstate", onKeysOfTheBrowser);
    };
  }, []);

  useEffect(() => {
    shown = { now: pathname, before: shown.now };
    const way = returning;
    returning = null;
    stopRestoring();
    if (way && pathOf(way.to) === pathname) restore(way);
  }, [pathname]);
}

const PATIENCE_MS = 3000;
/** Whoever moves on their own is left alone. */
const OWN_WAY = ["wheel", "touchmove", "pointerdown", "keydown"];

/** The list may still have to be loaded, and until then the page is not long enough. */
function restore({ to, from }: Way) {
  stopRestoring();
  const content = contentOf();
  if (!content) return;
  const top = positions.get(to) ?? 0;
  const until = performance.now() + PATIENCE_MS;
  let isThere = false;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const stop = () => {
    clearTimeout(timer);
    for (const kind of OWN_WAY) window.removeEventListener(kind, stop);
  };
  const tryIt = () => {
    if (!isThere) content.scrollTop = top;
    isThere ||= Math.abs(content.scrollTop - top) < 2;
    // The keyboard goes on at the entry that somebody comes from.
    const entry = content.querySelector<HTMLElement>(`a[href="${CSS.escape(from)}"]`);
    if (entry && isFocusLost()) entry.focus({ preventScroll: true });
    if ((isThere && entry) || performance.now() > until) stop();
    else timer = setTimeout(tryIt, 50);
  };
  for (const kind of OWN_WAY) window.addEventListener(kind, stop, { passive: true });
  stopRestoring = stop;
  tryIt();
}
