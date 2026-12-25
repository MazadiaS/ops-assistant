import { beforeEach, expect, test, vi } from "vitest";

import { Drafts } from "@/lib/drafts";

beforeEach(() => sessionStorage.clear());

test("what was typed is still there after a reload", () => {
  new Drafts("dana").set("chat/new", "The printer");
  expect(new Drafts("dana").get("chat/new")).toBe("The printer");
});

test("nobody else gets to see it, not even later", () => {
  new Drafts("dana").set("chat/new", "The printer");
  expect(new Drafts("renee").get("chat/new")).toBeUndefined();
  expect(sessionStorage).toHaveLength(0);
});

test("an empty text is no draft", () => {
  const drafts = new Drafts("dana");
  drafts.set("chat/new", "The printer");
  drafts.set("chat/new", "");
  expect(drafts.get("chat/new")).toBeUndefined();
  expect(new Drafts("dana").get("chat/new")).toBeUndefined();
});

test("a full or broken storage does not keep anybody from typing", () => {
  const drafts = new Drafts("dana");
  const heard = vi.fn();
  drafts.subscribe(heard);
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("full", "QuotaExceededError");
  });
  drafts.set("chat/new", "The printer");
  expect(drafts.get("chat/new")).toBe("The printer");
  expect(heard).toHaveBeenCalledOnce();
  vi.restoreAllMocks();
  sessionStorage.setItem("ops.drafts", "{not json");
  expect(new Drafts("dana").get("chat/new")).toBeUndefined();
});
