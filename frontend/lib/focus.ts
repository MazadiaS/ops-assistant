/*
 * Where the keyboard goes on. When the element with the focus disappears, browsers start again at
 * the top of the page, and somebody who works without a mouse has to find their way back.
 */

/** Nothing has it, or only the frame around everything: the page, or a dialog as a whole. */
export function isFocusLost(): boolean {
  return document.activeElement?.matches("body, main, [role=dialog]") ?? true;
}

/**
 * Remembers an element, and returns the way back to it. Lists are drawn anew when something in
 * them changes: then it leads to the element that does the same thing now, or else to the nearest
 * entry that is still there.
 */
export function wayBack(element = document.activeElement): () => void {
  const from = openerOf(element);
  // The details of something are not part of the list, but its entry has a button for the same thing.
  const entry = (from?.closest(ENTRY) ?? (from && twinOf(from))?.closest(ENTRY)) || null;
  const others = entry ? neighboursOf(entry) : [];
  return () => {
    const target = from?.isConnected ? from : ((from && twinOf(from)) ?? firstWayInto(others));
    target?.focus();
    if (isFocusLost()) document.getElementById("content")?.focus({ preventScroll: true });
  };
}

const ENTRY = "li, tr";

/** The entries of a menu are gone as soon as one of them was chosen. The button of the menu is still there. */
function openerOf(element: Element | null): HTMLElement | null {
  const menu = element?.closest("[role=menu]");
  const opener = menu ? document.getElementById(menu.getAttribute("aria-labelledby") ?? "") : element;
  return opener === document.body ? null : (opener as HTMLElement | null);
}

function twinOf(element: HTMLElement): HTMLElement | null {
  const name = ["href", "aria-label"].find((one) => element.getAttribute(one));
  if (!name) return null;
  const isTwin = (other: Element) =>
    other !== element && other.getAttribute(name) === element.getAttribute(name);
  return [...document.querySelectorAll<HTMLElement>(element.localName)].find(isTwin) ?? null;
}

/** Those that follow, and then those before it. The nearest come first. */
function neighboursOf(entry: Element): Element[] {
  const all = [...(entry.parentElement?.children ?? [])];
  const position = all.indexOf(entry);
  return [...all.slice(position + 1), ...all.slice(0, position).reverse()];
}

function firstWayInto(entries: Element[]): HTMLElement | null {
  for (const entry of entries.filter((one) => one.isConnected)) {
    const way = entry.querySelector<HTMLElement>("a[href]") ?? entry.querySelector("button");
    if (way) return way;
  }
  return null;
}

/** For work that makes entries of a list disappear, perhaps the one that has the focus. */
export async function keepFocus(work: () => Promise<unknown>, back = wayBack()) {
  await work();
  // The lists are drawn a moment after their data has arrived.
  setTimeout(() => isFocusLost() && back(), 80);
}

/** Goes on at another element if the one with the focus is about to disappear. */
export function goOnAt(id: string) {
  // The page is drawn again a moment after whatever somebody has just pressed.
  setTimeout(() => {
    // Moving on would undo what somebody has just marked for copying.
    if (isFocusLost() && window.getSelection()?.isCollapsed !== false)
      document.getElementById(id)?.focus({ preventScroll: true });
  }, 80);
}

/**
 * Moves the focus to a field or a button that comes only with the next page, or that a dialog which
 * is just closing still keeps out of reach.
 */
export function focusSoon(id: string) {
  // At once if possible: phones show their keyboard only as an immediate answer to a touch.
  if (goTo(id)) return;
  let tries = 40;
  const timer = setInterval(() => {
    if (goTo(id) || --tries === 0) clearInterval(timer);
  }, 50);
}

function goTo(id: string): boolean {
  const target = document.getElementById(id);
  target?.focus();
  if (!target || target !== document.activeElement) return false;
  // One goes on writing behind what is already there.
  if (target instanceof HTMLTextAreaElement || target instanceof HTMLInputElement)
    target.setSelectionRange(target.value.length, target.value.length);
  return true;
}

/** While somebody writes elsewhere, or answers a question, no other field may draw the keys to itself. */
export function isFocusInUse(): boolean {
  const busy =
    "input, textarea, select, [contenteditable=true], [role=dialog], [role=alertdialog], [role=menu]";
  return document.activeElement?.closest(busy) != null;
}

/** The fields that other places send people to. */
export const FIELD = { message: "message", microphone: "microphone" };
