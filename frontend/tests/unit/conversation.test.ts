import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, test } from "vitest";

import { blocksOf, textOf, turnsOf } from "@/components/chat/turns";
import {
  applyEvent,
  begin,
  conversationKey,
  isUnanswered,
  loseSight,
  NOTHING_YET,
  openCalls,
  replaceCall,
  type Progress,
} from "@/lib/conversation";
import type { AgentEvent, ConversationDetail } from "@/types";

import { conversation, conversationWith, message, toolCall } from "./fixtures";

let queries: QueryClient;
const known = () => queries.getQueryData<ConversationDetail>(conversationKey("c1"))!;

beforeEach(() => {
  queries = new QueryClient();
});

/** Plays events, and returns the progress at the end. */
function play(...events: AgentEvent[]): Progress {
  return events.reduce(
    (progress, event) => ({ ...progress, ...applyEvent(queries, "c1", event, progress) }),
    NOTHING_YET,
  );
}

describe("while the assistant works", () => {
  beforeEach(() => begin(queries, conversation()));

  it("shows words as they come, and then the finished message instead", () => {
    const delta = (text: string): AgentEvent => ({ event: "text.delta", data: { text } });
    expect(play(delta("Good "), delta("morning"))).toMatchObject({ text: "Good morning" });
    const answer = message("assistant", "Good morning");
    expect(play(delta("Good "), { event: "message.completed", data: { message: answer } })).toEqual(
      NOTHING_YET,
    );
    expect(known().messages).toEqual([answer]);
  });

  it("forgets the words of an attempt that did not work", () => {
    const progress = play(
      { event: "text.delta", data: { text: "Half an ans" } },
      { event: "text.reset", data: {} },
      { event: "text.delta", data: { text: "An answer" } },
    );
    expect(progress.text).toBe("An answer");
  });

  it("follows an action from its beginning to its end", () => {
    const call = toolCall({ id: "x" });
    const other = toolCall({ id: "y" });
    const step = message("assistant", [call, other]);
    play(
      { event: "tool.preparing", data: { title: "Search tasks" } },
      { event: "message.completed", data: { message: step } },
      { event: "tool.finished", data: { call: { ...call, status: "succeeded", summary: "3 tasks" } } },
    );
    const calls = known().messages[0]!.parts.map((part) => part.type === "tool" && part.call.status);
    expect(calls).toEqual(["succeeded", "running"]);
  });

  it("does not show a message twice when it comes twice", () => {
    const answer = message("assistant", "Yes");
    const completed: AgentEvent = { event: "message.completed", data: { message: answer } };
    play(completed, completed);
    expect(known().messages).toHaveLength(1);
  });
});

test("a conversation that is not loaded stays unknown: nothing is made up", () => {
  play({ event: "message.completed", data: { message: message("assistant", "Hi") } });
  replaceCall(queries, "c1", toolCall());
  expect(known()).toBeUndefined();
});

test("losing the connection means asking the server, until a new event says otherwise", () => {
  queries.setQueryData(conversationKey("c1"), conversationWith([message("user", "Hi")]));
  loseSight(queries, "c1");
  expect(known().is_working).toBe(true);
  begin(queries, conversation());
  expect(known()).toMatchObject({ is_working: false, messages: [{ role: "user" }] });
});

describe("a conversation without an answer", () => {
  const waiting = toolCall({ status: "pending_approval" });

  test.each([
    ["is empty", [], false],
    ["ends with the person", [message("user", "Hi")], true],
    ["ends with an answer", [message("user", "Hi"), message("assistant", "Hello")], false],
    ["ends in the middle of the work", [message("assistant", [toolCall({ status: "succeeded" })])], true],
    ["waits for the person", [message("assistant", [toolCall({ status: "succeeded" }), waiting])], false],
  ])("%s", (_, messages, expected) => {
    expect(isUnanswered(conversationWith(messages))).toBe(expected);
    expect(isUnanswered(conversationWith(messages, { is_working: true }))).toBe(false);
  });

  it("lists what waits for a decision, but not old requests", () => {
    expect(openCalls(conversationWith([message("assistant", [toolCall(), waiting])]))).toEqual([waiting]);
    expect(openCalls(conversationWith([message("assistant", [waiting]), message("user", "No")]))).toEqual([]);
    expect(openCalls(undefined)).toEqual([]);
  });
});

test("questions and their answers belong together", () => {
  const [greeting, question, step, answer, next] = [
    message("assistant", "Hello"),
    message("user", "What is overdue?"),
    message("assistant", [toolCall(), toolCall()]),
    message("assistant", "Two tasks"),
    message("user", "Thanks"),
  ];
  const turns = turnsOf([greeting, question, step, answer, next]);
  expect(turns.map((turn) => [turn.question?.id ?? null, turn.steps.map(({ id }) => id)])).toEqual([
    [null, [greeting.id]],
    [question.id, [step.id, answer.id]],
    [next.id, []],
  ]);
});

test("actions that follow each other share one run sheet, across steps", () => {
  const steps = [
    message("assistant", [toolCall()]),
    message("assistant", [toolCall(), toolCall()]),
    message("assistant", "Done"),
    message("assistant", [toolCall()]),
  ];
  const blocks = blocksOf(steps);
  expect(blocks.map((block) => (block.type === "calls" ? block.calls.length : block.type))).toEqual([
    3,
    "text",
    1,
  ]);
  expect(new Set(blocks.map(({ key }) => key)).size).toBe(3);
  expect(textOf(steps[2])).toBe("Done");
  expect(textOf(null)).toBe("");
});
