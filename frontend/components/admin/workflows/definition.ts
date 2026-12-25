import type { Plain, Speak } from "@/lib/speak";
import type { InputField, Role, Workflow, WorkflowInput, WorkflowStep } from "@/types";

/** Everything is filled in here, so that every field of the editor has a value. */
export type Definition = {
  name: string;
  description: string;
  inputs: Required<InputField>[];
  steps: WorkflowStep[];
  min_role: Role;
  team_id: string | null;
  is_active: boolean;
};

export type StepType = NonNullable<WorkflowStep["type"]>;

export const STEP: Record<StepType, { label: Plain; hint: Plain }> = {
  create_task: { label: "Create a task", hint: "For a client, a team or a person." },
  notify: { label: "Notify somebody", hint: "In the app: a person, a team or the account manager." },
  add_note: { label: "Write a note", hint: "It appears in the activity of the client." },
  webhook: { label: "Call another system", hint: "Sends data to an address, for example Zapier or n8n." },
};

export const INPUT_TYPE: Record<Required<InputField>["type"], Plain> = {
  text: "A line of text",
  long_text: "A longer text",
  number: "A number",
  date: "A date",
  choice: "One of several options",
  client: "A client",
  person: "A colleague",
};

export const NEW: Definition = {
  name: "",
  description: "",
  inputs: [],
  steps: [],
  min_role: "support",
  team_id: null,
  is_active: true,
};

export const definitionOf = (workflow: Workflow): Definition => ({
  name: workflow.name,
  description: workflow.description,
  inputs: workflow.inputs.map((input) => ({
    key: input.key,
    label: input.label,
    type: input.type ?? "text",
    required: input.required ?? true,
    help: input.help ?? "",
    options: input.options ?? [],
  })),
  steps: workflow.steps as WorkflowStep[],
  min_role: workflow.min_role,
  team_id: workflow.team?.id ?? null,
  is_active: workflow.is_active,
});

/** Each letter of the first line in Latin ones. The hard and the soft sign, ъ and ь, have none. */
const CYRILLIC = "абвгдежзиклмнопрстуфхцчшщъыьэюяқғҳ";
const LATIN = "a b v g d e zh z i k l m n o p r s t u f kh ts ch sh shch  y  e yu ya q g h".split(" ");

/**
 * "Who leaves?" becomes "who_leaves", and "Кто уходит?" becomes "kto_ukhodit". Texts refer to an input by this
 * name, so it never changes again.
 */
export function keyFor(label: string, taken: readonly string[]): string {
  const base =
    label
      .normalize("NFKD")
      .toLowerCase()
      // Accents, and apostrophes within a word: "o‘qituvchi" becomes "oqituvchi".
      .replace(/\p{M}|[‘’ʻʼ'`]/gu, "")
      .replace(/[а-яқғҳ]/g, (letter) => LATIN[CYRILLIC.indexOf(letter)] ?? "")
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^[^a-z]+|_+$/g, "")
      .slice(0, 34)
      .replace(/_+$/, "") || "input";
  if (!taken.includes(base)) return base;
  let number = 2;
  while (taken.includes(`${base}_${number}`)) number++;
  return `${base}_${number}`;
}

export function newStep(t: Speak, type: StepType, inputs: Definition["inputs"]): WorkflowStep {
  const client = inputs.find((input) => input.type === "client")?.key ?? null;
  const name = t(STEP[type].label);
  switch (type) {
    case "create_task":
      return {
        type,
        name,
        title: "",
        description: "",
        kind: "internal",
        priority: "normal",
        due_in_days: null,
        client_input: client,
        team_id: null,
        assignee: null,
      };
    case "notify":
      return { type, name, to: "starter", team_id: null, client_input: client, title: "", message: "" };
    case "add_note":
      return { type, name, client_input: client ?? "", note: "" };
    case "webhook":
      return { type, name, url: "", data: {} };
  }
}

const RESULT = /(\{\{\s*steps\.)(\d+)(\.[^{}]*\}\})/g;

/** Changes the text of every template in a step. */
function mapTexts(step: WorkflowStep, how: (text: string) => string): WorkflowStep {
  switch (step.type) {
    case "notify":
      return { ...step, title: how(step.title), message: how(step.message ?? "") };
    case "add_note":
      return { ...step, note: how(step.note) };
    case "webhook":
      return {
        ...step,
        data: Object.fromEntries(Object.entries(step.data ?? {}).map(([name, text]) => [name, how(text)])),
      };
    default:
      return { ...step, title: how(step.title), description: how(step.description ?? "") };
  }
}

/**
 * Puts the steps into another order, or leaves some out. Texts refer to the results of a step by
 * its number, so these numbers have to move along. If the step is gone, another one has its number
 * now. The text must not quietly mean that one: the server refuses "removed", and says why.
 */
export function reorder(steps: WorkflowStep[], order: number[]): WorkflowStep[] {
  return order.map((from) =>
    mapTexts(steps[from]!, (text) =>
      text.replace(RESULT, (all, before: string, number: string, after: string) => {
        const was = Number(number) - 1;
        if (!steps[was]) return all;
        const now = order.indexOf(was);
        return `${before}${now < 0 ? "removed" : now + 1}${after}`;
      }),
    ),
  );
}

export type Reference = { label: string; text: string };

/** What a text of this step can refer to. */
export function referencesFor(t: Speak, definition: Definition, index: number): Reference[] {
  const inputs = definition.inputs.flatMap(({ key, label, type }): Reference[] => {
    if (!key) return [];
    const itself = { label, text: `{{inputs.${key}}}` };
    return type === "person"
      ? [itself, { label: t("{person}: email", { person: label }), text: `{{inputs.${key}.email}}` }]
      : [itself];
  });
  const results = definition.steps.slice(0, index).flatMap((step, position): Reference[] =>
    step.type === "create_task"
      ? [
          {
            label: t("Number of the task from step {number}", { number: position + 1 }),
            text: `{{steps.${position + 1}.number}}`,
          },
          {
            label: t("Link to the task from step {number}", { number: position + 1 }),
            text: `{{steps.${position + 1}.link}}`,
          },
        ]
      : [],
  );
  return [
    ...inputs,
    ...results,
    { label: t("Who started it"), text: "{{run.started_by}}" },
    { label: t("Today’s date"), text: "{{run.date}}" },
  ];
}

/** As the server wants it. Inputs that were never left get their name now. */
export function toInput(definition: Definition): WorkflowInput {
  const taken = definition.inputs.map(({ key }) => key).filter(Boolean);
  return {
    ...definition,
    name: definition.name.trim(),
    description: definition.description.trim(),
    inputs: definition.inputs.map((input) => {
      if (input.key) return input;
      const key = keyFor(input.label, taken);
      taken.push(key);
      return { ...input, key };
    }),
  };
}
