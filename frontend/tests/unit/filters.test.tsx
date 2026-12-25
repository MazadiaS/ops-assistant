import { act, renderHook } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { useFilters } from "@/lib/filters";

// Next.js itself notices when the address changes. Here the test renders once more.
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(window.location.search) }));

const open = (address: string) => {
  window.history.replaceState(null, "", address);
  return renderHook(() => useFilters(["status", "client"]));
};

beforeEach(() => window.history.replaceState(null, "", "/"));

test("the address says what is filtered", () => {
  const { result } = open("/tasks?status=open&other=1&offset=50");
  expect(result.current.values).toEqual({ status: "open", client: "" });
  expect(result.current.offset).toBe(50);
  expect(result.current.isFiltered).toBe(true);
});

test("another filter begins at the beginning, and leaves the rest of the address alone", () => {
  const { result, rerender } = open("/tasks?status=open&other=1&offset=50");
  act(() => result.current.set({ client: "Lindqvist & Marsh" }));
  expect(window.location.search).toBe("?status=open&other=1&client=Lindqvist+%26+Marsh");
  rerender();
  expect(result.current.values.client).toBe("Lindqvist & Marsh");
  act(() => result.current.set({ status: "", client: "" }));
  expect(window.location.search).toBe("?other=1");
});

test("leafing through keeps the filters", () => {
  const { result } = open("/tasks?status=open");
  act(() => result.current.goTo(100));
  expect(window.location.search).toBe("?status=open&offset=100");
  act(() => result.current.goTo(0));
  expect(window.location.search).toBe("?status=open");
});

test.each(["abc", "-50", ""])("an offset of “%s” is the beginning", (offset) => {
  expect(open(`/tasks?offset=${offset}`).result.current.offset).toBe(0);
});
