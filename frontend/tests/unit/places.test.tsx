import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { goBackTo, rememberAddress, useLastAddress, usePlaces } from "@/lib/places";

let pathname = "/";
vi.mock("next/navigation", () => ({ usePathname: () => pathname }));

const ENTRY = "/tasks/1042";

/** The list has one entry, and a task has nothing. */
function Frame() {
  usePlaces();
  return (
    <main id="content" tabIndex={-1}>
      {pathname === "/tasks" && <a href={ENTRY}>Printer</a>}
    </main>
  );
}

let rerender: (what: React.ReactNode) => void;
const content = () => document.getElementById("content")!;

/** The address changes first, and then what is drawn. */
function goTo(address: string) {
  window.history.pushState(null, "", address);
  draw();
}
function draw() {
  pathname = window.location.pathname;
  act(() => rerender(<Frame />));
}
function scrollTo(top: number) {
  content().scrollTop = top;
  content().dispatchEvent(new Event("scroll"));
}

beforeEach(() => {
  vi.useFakeTimers();
  window.history.replaceState(null, "", "/tasks?priority=high");
  pathname = "/tasks";
  rerender = render(<Frame />).rerender;
  scrollTo(400);
  goTo(ENTRY);
  scrollTo(0);
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

test("the link back leads to the same place, and to the entry one comes from", () => {
  goBackTo("/tasks?priority=high");
  goTo("/tasks?priority=high");
  expect(content().scrollTop).toBe(400);
  expect(document.activeElement?.textContent).toBe("Printer");
});

// Browsers call listeners of the window in the order in which they came, and Next.js may be the first.
test.each(["before", "after"])("so do the keys of the browser, if the page is drawn %s", (when) => {
  window.history.replaceState(null, "", "/tasks?priority=high");
  if (when === "before") draw();
  window.dispatchEvent(new PopStateEvent("popstate"));
  if (when === "after") draw();
  expect(content().scrollTop).toBe(400);
  expect(document.activeElement?.textContent).toBe("Printer");
});

test("another way to the list begins at its top", () => {
  goTo("/tasks?priority=high");
  expect(content().scrollTop).toBe(0);
  expect(document.activeElement).toBe(document.body);
});

test("whoever moves on their own while the list is loading is left alone", () => {
  goBackTo("/tasks?priority=high");
  // It is still short, so it cannot be as far down as it was.
  const setTop = vi.spyOn(content(), "scrollTop", "set").mockImplementation(() => undefined);
  goTo("/tasks?priority=high");
  vi.advanceTimersByTime(100);
  const tries = setTop.mock.calls.length;
  expect(tries).toBeGreaterThan(1);
  window.dispatchEvent(new Event("wheel"));
  vi.advanceTimersByTime(1000);
  expect(setTop).toHaveBeenCalledTimes(tries);
});

test("a list is known by the filters it had last", () => {
  const Address = () => <p>{useLastAddress("/clients")}</p>;
  const first = render(<Address />);
  expect(first.container.textContent).toBe("/clients");
  first.unmount();
  window.history.pushState(null, "", "/clients?q=harbor");
  rememberAddress();
  expect(render(<Address />).container.textContent).toBe("/clients?q=harbor");
});
