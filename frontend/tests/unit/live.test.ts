import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { AFFECTED, collector } from "@/lib/live";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

test("several messages about one change load everything once", () => {
  const load = vi.fn();
  const news = collector(load);
  news.add(AFFECTED["task.changed"]!);
  news.add(AFFECTED["client.changed"]!);
  expect(load).not.toHaveBeenCalled();
  vi.advanceTimersByTime(50);
  expect(load).toHaveBeenCalledOnce();
  expect(new Set(load.mock.calls[0]![0])).toEqual(
    new Set(["tasks", "task", "client", "clients", "activity"]),
  );
});

test("a busy day does not mean a request for every change", () => {
  const load = vi.fn();
  const news = collector(load);
  for (let change = 0; change < 200; change++) {
    news.add(["tasks"]);
    vi.advanceTimersByTime(20);
  }
  vi.advanceTimersByTime(1_000);
  // Four seconds, twice per second. The last change is not forgotten.
  expect(load.mock.calls.length).toBeGreaterThanOrEqual(7);
  expect(load.mock.calls.length).toBeLessThanOrEqual(10);
});

test("nothing is loaded for news that mean nothing here, or after leaving", () => {
  const load = vi.fn();
  const news = collector(load);
  news.add([]);
  vi.advanceTimersByTime(1_000);
  news.add(["tasks"]);
  news.stop();
  vi.advanceTimersByTime(1_000);
  expect(load).not.toHaveBeenCalled();
});
