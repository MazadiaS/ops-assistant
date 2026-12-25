import { expect, test } from "vitest";

import { combine } from "@/components/activity/feed";
import { outcomeOf } from "@/components/admin/audit";
import { readersOf } from "@/components/knowledge/marks";
import { english } from "@/lib/speak";
import type { Activity, Document } from "@/types";

let count = 0;
const entry = (summary: string, minutesAgo: number, change: Partial<Activity> = {}): Activity => ({
  id: String(++count),
  created_at: new Date(Date.UTC(2026, 11, 23, 12) - minutesAgo * 60_000).toISOString(),
  kind: "work",
  via: "app",
  actor_id: "dana",
  actor_name: "Dana Whitfield",
  action: "task.updated",
  entity_type: "task",
  entity_id: "1042",
  entity_label: null,
  summary,
  data: {},
  client: null,
  conversation_id: null,
  ...change,
});

const summaries = (entries: Activity[]) => combine(entries).map(({ summary }) => summary);

test("several changes to one thing in a few minutes are one entry, told in their order", () => {
  expect(
    summaries([
      entry("Changed task #1042: due December 24", 0),
      entry("Changed task #1042: priority high", 2),
      entry("Changed task #1042: status in progress", 5),
    ]),
  ).toEqual(["Changed task #1042: status in progress, priority high, due December 24"]);
});

test("they are also one entry in the other languages", () => {
  expect(
    summaries([
      entry("Изменена задача #1042: срок 24 декабря", 0),
      entry("Изменена задача #1042: приоритет высокий", 2),
    ]),
  ).toEqual(["Изменена задача #1042: приоритет высокий, срок 24 декабря"]);
});

test("what somebody else did, or later, or in another way, stays on its own", () => {
  const first = entry("Changed task #1042: status done", 0);
  const others = [
    entry("Changed task #1042: priority high", 1, { actor_id: "renee" }),
    entry("Changed task #1042: priority low", 1, { via: "chat" }),
    entry("Changed task #1042: priority low", 30),
    entry("Changed task #1043: priority low", 1, { entity_id: "1043" }),
    entry("Commented on task #1042: Hello", 1, { action: "task.commented" }),
  ];
  for (const other of others) expect(summaries([first, other])).toHaveLength(2);
  expect(combine([])).toEqual([]);
});

test("nothing that was declined looks as if it had been done", () => {
  const wordsFor = (action: string) => {
    const outcome = outcomeOf(action);
    return outcome && english(outcome.words);
  };
  expect(wordsFor("tool.succeeded")).toBeNull();
  expect(wordsFor("task.created")).toBeNull();
  expect(wordsFor("tool.declined")).toBe("Declined");
  expect(wordsFor("tool.denied")).toBe("Not allowed");
  expect(wordsFor("tool.failed")).toBe("Did not work");
  expect(wordsFor("tool.something_new")).toBeNull();
  expect(wordsFor("auth.failed")).toBe("Refused");
});

test("who can read a document", () => {
  const team = { id: "1", name: "Service Desk" };
  const client = { id: "2", name: "Harbor Dental" };
  const who = (min_role: Document["min_role"], where: Partial<Document> = {}) =>
    readersOf(english, { min_role, team: null, client: null, ...where });
  expect(who("support")).toBe("Everybody");
  expect(who("support", { team })).toBe("Everybody in Service Desk");
  expect(who("support", { client })).toBe("Everybody in the client’s team");
  expect(who("manager")).toBe("Managers");
  expect(who("manager", { team })).toBe("Managers of Service Desk");
  expect(who("admin", { team })).toBe("Administrators");
});
