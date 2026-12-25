import { act, cleanup, render, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Pager } from "@/components/pager";
import { changed } from "@/lib/changes";
import { DraftsProvider, useChanges, useOutgoing } from "@/lib/drafts";

vi.mock("@/lib/session", () => ({ useSession: () => ({ me: { user: { id: "dana" } } }) }));

beforeEach(() => sessionStorage.clear());
afterEach(cleanup);

const TASK = { title: "Printer", description: "Room 2" };
type Task = typeof TASK;

/** The form of a task, as somebody has it open while colleagues change the task. */
const open = (task: Task) =>
  renderHook((saved: Task) => useChanges("task/1/text", saved), {
    initialProps: task,
    wrapper: DraftsProvider,
  });

describe("only what is different", () => {
  it("is sent", () => {
    const client = { id: "c1", name: "Harbor Dental" };
    const before = { title: "Codes", client, tags: ["a", "b"], team: null as string | null };
    expect(changed(before, { ...before })).toEqual({});
    expect(changed(before, { ...before, client: { ...client }, tags: ["a", "b"] })).toEqual({});
    expect(changed(before, { ...before, tags: ["b", "a"], team: "t1" })).toEqual({
      tags: ["b", "a"],
      team: "t1",
    });
    expect(changed({ role: "manager" as string | null }, { role: null })).toEqual({ role: null });
  });

  it("is kept, and everything else is what colleagues have written", () => {
    const form = open(TASK);
    expect(form.result.current.isChanged).toBe(false);
    act(() => form.result.current.change({ title: "Scanner" }));
    form.rerender({ ...TASK, description: "Room 12" });
    expect(form.result.current.value).toEqual({ title: "Scanner", description: "Room 12" });
    expect(form.result.current.isChanged).toBe(true);
  });

  it("is there again after somebody has looked at something else", () => {
    const form = open(TASK);
    act(() => form.result.current.change({ description: "" }));
    form.unmount();
    const again = open(TASK);
    expect(again.result.current.value).toEqual({ title: "Printer", description: "" });
    expect(again.result.current.isChanged).toBe(true);
    act(() => again.result.current.forget());
    expect(again.result.current.value).toEqual(TASK);
  });

  it("is nothing if somebody writes back what was there, or if it has been saved meanwhile", () => {
    const form = open(TASK);
    act(() => form.result.current.change({ title: "Scanner" }));
    act(() => form.result.current.change({ title: "Printer" }));
    expect(form.result.current.isChanged).toBe(false);
    act(() => form.result.current.change({ title: "Scanner" }));
    form.rerender({ ...TASK, title: "Scanner" });
    expect(form.result.current.isChanged).toBe(false);
  });
});

describe("whoever replaces what a colleague has written", () => {
  const isTold = (change: Partial<Task>, now: Partial<Task>) => {
    const form = open(TASK);
    act(() => form.result.current.change(change));
    form.rerender({ ...TASK, ...now });
    return form.result.current.isOvertaken;
  };

  it("is told", () => {
    expect(isTold({ title: "Scanner" }, { title: "Copier" })).toBe(true);
    expect(isTold({ title: "Scanner", description: "" }, { description: "Room 12" })).toBe(true);
  });

  it("is not told if nothing gets lost", () => {
    expect(isTold({ title: "Scanner" }, {})).toBe(false);
    expect(isTold({ title: "Scanner" }, { description: "Room 12" })).toBe(false);
    expect(isTold({ title: "Scanner" }, { title: "Scanner" })).toBe(false);
  });

  it("is not told about something that was there when they began with it", () => {
    const form = open(TASK);
    act(() => form.result.current.change({ title: "Scanner" }));
    form.rerender({ ...TASK, description: "Room 12" });
    act(() => form.result.current.change({ description: "Room 12, on the left" }));
    expect(form.result.current.isOvertaken).toBe(false);
    form.rerender({ ...TASK, description: "Room 13" });
    expect(form.result.current.isOvertaken).toBe(true);
    // Still true when they come back later, and go on.
    form.unmount();
    const again = open({ ...TASK, description: "Room 13" });
    act(() => again.result.current.change({ description: "Room 12, on the right" }));
    expect(again.result.current.isOvertaken).toBe(true);
  });
});

describe("a text that is sent", () => {
  const field = () => renderHook(() => useOutgoing("task/1/comment"), { wrapper: DraftsProvider }).result;

  it("makes room for the next one at once", () => {
    const comment = field();
    act(() => comment.current.change(" The part is here. "));
    let sent = "";
    act(() => void (sent = comment.current.take()));
    expect(sent).toBe("The part is here.");
    expect(comment.current.text).toBe("");
  });

  it("comes back if it did not arrive, and what was written meanwhile stays", () => {
    const comment = field();
    act(() => comment.current.giveBack("The part is here."));
    expect(comment.current.text).toBe("The part is here.");
    act(() => comment.current.change("Who has the key?"));
    act(() => comment.current.giveBack("The part is here."));
    expect(comment.current.text).toBe("The part is here.\n\nWho has the key?");
  });
});

describe("a list in parts", () => {
  const at = (offset: number, total: number) => {
    const onChange = vi.fn();
    render(<Pager total={total} offset={offset} limit={50} onChange={onChange} />);
    return onChange.mock.calls;
  };

  it.each([
    ["the last entries were deleted", 100, 100, 50],
    ["only a few are left", 150, 3, 0],
    ["none is left", 50, 0, 0],
  ])("goes back to the last part if %s", (_, offset, total, last) => {
    expect(at(offset, total)).toEqual([[last]]);
  });

  it.each([
    [0, 0],
    [0, 50],
    [50, 51],
    [100, 150],
  ])("stays where there is something: part %s of %s", (offset, total) => {
    expect(at(offset, total)).toEqual([]);
  });
});
