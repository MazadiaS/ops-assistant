import { beforeEach, expect, test, vi } from "vitest";

import { focusSoon, goOnAt } from "@/lib/focus";

beforeEach(() => {
  document.body.innerHTML = `
    <main id="content" tabindex="-1"></main>
    <textarea id="message">Half a sentence</textarea>
    <button id="edit">Edit</button>`;
  document.body.focus();
  vi.useFakeTimers();
});

test("in a field, one goes on writing behind what is there", () => {
  focusSoon("message");
  const field = document.activeElement as HTMLTextAreaElement;
  expect(field.id).toBe("message");
  expect(field.selectionStart).toBe("Half a sentence".length);
});

test("a button can have it as well", () => {
  focusSoon("edit");
  expect(document.activeElement?.id).toBe("edit");
});

test("it waits for something that is still to come", () => {
  focusSoon("later");
  document.body.insertAdjacentHTML("beforeend", `<input id="later" value="abc">`);
  vi.advanceTimersByTime(60);
  expect(document.activeElement?.id).toBe("later");
});

test("the focus only goes on if nothing else has it", () => {
  goOnAt("message");
  vi.advanceTimersByTime(100);
  expect(document.activeElement?.id).toBe("message");

  document.getElementById("edit")!.focus();
  goOnAt("message");
  vi.advanceTimersByTime(100);
  expect(document.activeElement?.id).toBe("edit");
});
