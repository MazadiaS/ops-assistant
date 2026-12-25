import { describe, expect, it, test } from "vitest";

import {
  keyFor,
  NEW,
  newStep,
  referencesFor,
  reorder,
  STEP,
  toInput,
  type Definition,
  type StepType,
} from "@/components/admin/workflows/definition";
import { english } from "@/lib/speak";
import type { WorkflowStep } from "@/types";

const input = (label: string, values: Partial<Definition["inputs"][number]> = {}) => ({
  key: "",
  label,
  type: "text" as const,
  required: true,
  help: "",
  options: [],
  ...values,
});
const note = (text: string): WorkflowStep => ({
  type: "add_note",
  name: text,
  client_input: "c",
  note: text,
});
const noteOf = (step: WorkflowStep) => (step.type === "add_note" ? step.note : null);

test.each([
  ["Who leaves?", "who_leaves"],
  ["  Start date ", "start_date"],
  ["2nd contact", "nd_contact"],
  ["Büro & Straße", "buro_stra_e"],
  ["Кто увольняется, и когда?", "kto_uvolnyaetsya_i_kogda"],
  ["Объём", "obem"],
  ["Yangi o‘qituvchi", "yangi_oqituvchi"],
  ["Ўқувчи", "uquvchi"],
  ["负责人", "input"],
  ["???", "input"],
])("“%s” gets the name %s", (label, expected) => {
  expect(keyFor(label, [])).toBe(expected);
});

test("every input has a name of its own that the server accepts", () => {
  const taken: string[] = [];
  for (const label of ["Date", "date!", "Date?", "x".repeat(80), "x".repeat(90)]) {
    const key = keyFor(label, taken);
    expect(key).toMatch(/^[a-z][a-z0-9_]{0,39}$/);
    expect(taken).not.toContain(key);
    taken.push(key);
  }
  expect(taken.slice(0, 3)).toEqual(["date", "date_2", "date_3"]);
});

describe("another order of the steps", () => {
  const steps = [note("one"), note("two"), note("after {{steps.1.number}} and {{ steps.2.link }}")];

  it("takes the references along", () => {
    expect(reorder(steps, [1, 0, 2]).map(noteOf)).toEqual([
      "two",
      "one",
      "after {{steps.2.number}} and {{ steps.1.link }}",
    ]);
  });

  it("breaks a reference to a step that is gone, instead of quietly meaning another one", () => {
    expect(reorder(steps, [1, 2]).map(noteOf)).toEqual([
      "two",
      "after {{steps.removed.number}} and {{ steps.1.link }}",
    ]);
  });

  it("changes nothing else", () => {
    const text = "steps.1 and {{inputs.steps}} and {{steps.10.link}}";
    expect(reorder([note("a"), note(text)], [1, 0]).map(noteOf)).toEqual([text, "a"]);
  });

  test("works in every kind of step", () => {
    const text = "{{steps.1.link}}";
    const all: WorkflowStep[] = [
      { ...newStep(english, "create_task", []), title: text, description: text } as WorkflowStep,
      { ...newStep(english, "notify", []), title: text, message: text } as WorkflowStep,
      { ...newStep(english, "add_note", []), note: text } as WorkflowStep,
      { ...newStep(english, "webhook", []), data: { one: text } } as WorkflowStep,
    ];
    const moved = JSON.stringify(reorder([note("first"), ...all], [1, 2, 3, 4, 0]));
    expect(moved.match(/\{\{steps\.5\.link\}\}/g)).toHaveLength(6);
    expect(moved).not.toContain("steps.1.");
  });
});

test("a step can refer to what exists before it", () => {
  const definition: Definition = {
    ...NEW,
    inputs: [input("Who", { key: "who", type: "person" }), input("Not named yet")],
    steps: [
      newStep(english, "create_task", []),
      newStep(english, "notify", []),
      newStep(english, "create_task", []),
    ],
  };
  const texts = (index: number) => referencesFor(english, definition, index).map(({ text }) => text);
  const always = ["{{run.started_by}}", "{{run.date}}"];
  expect(texts(0)).toEqual(["{{inputs.who}}", "{{inputs.who.email}}", ...always]);
  expect(texts(2)).toEqual([
    "{{inputs.who}}",
    "{{inputs.who.email}}",
    "{{steps.1.number}}",
    "{{steps.1.link}}",
    ...always,
  ]);
});

test("new steps are about the client that the workflow asks for", () => {
  const inputs = [input("Client", { key: "client", type: "client" })];
  for (const type of Object.keys(STEP) as StepType[]) {
    const step = newStep(english, type, inputs);
    if ("client_input" in step) expect(step.client_input).toBe("client");
  }
});

test("inputs get their names when they are saved", () => {
  const saved = toInput({
    ...NEW,
    name: " Onboarding ",
    inputs: [input("Date"), input("Start", { key: "date" }), input("Date")],
  });
  expect(saved.name).toBe("Onboarding");
  expect(saved.inputs?.map(({ key }) => key)).toEqual(["date_2", "date", "date_3"]);
});
