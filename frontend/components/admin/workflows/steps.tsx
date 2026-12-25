"use client";

import { PlusIcon, XIcon } from "lucide-react";
import { useState } from "react";

import {
  newStep,
  referencesFor,
  reorder,
  STEP,
  type Definition,
  type Reference,
  type StepType,
} from "@/components/admin/workflows/definition";
import { Move } from "@/components/admin/workflows/inputs";
import { TemplateField } from "@/components/admin/workflows/template-field";
import { useT } from "@/components/language";
import { Sheet, SheetHeader } from "@/components/page";
import { TeamSelect } from "@/components/pickers";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { Select } from "@/components/ui/select";
import { options, TASK_KIND, TASK_PRIORITY } from "@/lib/labels";
import type { TaskKind, TaskPriority, WorkflowStep } from "@/types";

const MOST = 20;
const NONE = "none";

type Of<Type extends StepType> = Extract<WorkflowStep, { type?: Type }>;
type StepProps<Type extends StepType> = {
  step: Of<Type>;
  set: (change: Partial<Of<Type>>) => void;
  definition: Definition;
  references: Reference[];
};

export function StepsEditor({
  definition,
  onChange,
}: {
  definition: Definition;
  onChange: (steps: WorkflowStep[]) => void;
}) {
  const t = useT();
  const { steps, inputs } = definition;
  const all = steps.map((_, index) => index);
  const swap = (index: number, other: number) =>
    onChange(reorder(steps, all.with(index, other).with(other, index)));
  return (
    <Sheet>
      <SheetHeader
        title={t("What happens then")}
        description={t(
          "One step after the other. If one fails, the rest waits, and somebody can go on from there.",
        )}
        className="border-b"
      />
      <ol>
        {steps.map((step, index) => (
          <li key={index} className="grid gap-3 border-b p-4">
            <div className="flex items-start gap-3">
              <span
                aria-hidden
                className="mt-7 grid size-6 shrink-0 place-items-center rounded-full bg-secondary text-xs font-bold tabular-nums"
              >
                {index + 1}
              </span>
              <Field label={t(STEP[step.type ?? "create_task"].label)} className="flex-1">
                {(control) => (
                  <Input
                    maxLength={120}
                    placeholder={t("What it is called while it runs")}
                    value={step.name}
                    onChange={(event) => onChange(steps.with(index, { ...step, name: event.target.value }))}
                    {...control}
                  />
                )}
              </Field>
              <div className="mt-6.5">
                <Move
                  what={step.name || t("step {number}", { number: index + 1 })}
                  onUp={index > 0 ? () => swap(index, index - 1) : undefined}
                  onDown={index < steps.length - 1 ? () => swap(index, index + 1) : undefined}
                  onRemove={() =>
                    onChange(
                      reorder(
                        steps,
                        all.filter((one) => one !== index),
                      ),
                    )
                  }
                />
              </div>
            </div>
            <div className="grid gap-3 sm:ml-9 sm:grid-cols-2">
              <Body
                step={step}
                set={(change) => onChange(steps.with(index, { ...step, ...change } as WorkflowStep))}
                definition={definition}
                references={referencesFor(t, definition, index)}
              />
              <Condition
                step={step}
                inputs={inputs}
                onChange={(only_if) => onChange(steps.with(index, { ...step, only_if }))}
              />
            </div>
          </li>
        ))}
      </ol>
      {steps.length < MOST && (
        <div className="p-4">
          <Menu>
            <MenuTrigger asChild>
              <Button variant="outline" size="sm">
                <PlusIcon /> {t("Add a step")}
              </Button>
            </MenuTrigger>
            <MenuContent align="start">
              {(Object.keys(STEP) as StepType[]).map((type) => (
                <MenuItem key={type} onSelect={() => onChange([...steps, newStep(t, type, inputs)])}>
                  <span className="grid">
                    {t(STEP[type].label)}
                    <span className="text-xs text-muted-foreground">{t(STEP[type].hint)}</span>
                  </span>
                </MenuItem>
              ))}
            </MenuContent>
          </Menu>
        </div>
      )}
    </Sheet>
  );
}

function Body(props: {
  step: WorkflowStep;
  set: (change: object) => void;
  definition: Definition;
  references: Reference[];
}) {
  const { step } = props;
  switch (step.type) {
    case "notify":
      return <NotifyFields {...props} step={step} />;
    case "add_note":
      return <NoteFields {...props} step={step} />;
    case "webhook":
      return <WebhookFields {...props} step={step} />;
    default:
      return <TaskFields {...props} step={step} />;
  }
}

/** Which of the questions says what client it is about. */
function ClientInput({
  value,
  onChange,
  inputs,
  none,
}: {
  value: string | null | undefined;
  onChange: (key: string | null) => void;
  inputs: Definition["inputs"];
  none?: string;
}) {
  const t = useT();
  const clients = inputs.filter(({ type, key }) => type === "client" && key);
  return (
    <Field
      label={t("Client")}
      error={!none && clients.length === 0 ? t("Add a question for a client first.") : undefined}
    >
      {(control) => (
        <Select
          value={value || (none ? NONE : "")}
          onChange={(key) => onChange(key === NONE ? null : key)}
          placeholder={t("Please choose")}
          options={[
            ...(none ? [{ value: NONE, label: none }] : []),
            ...clients.map(({ key, label }) => ({ value: key, label })),
          ]}
          {...control}
        />
      )}
    </Field>
  );
}

const people = (inputs: Definition["inputs"]) =>
  inputs.filter(({ type, key }) => type === "person" && key).map(({ key, label }) => ({ value: key, label }));

function TaskFields({ step, set, definition: { inputs }, references }: StepProps<"create_task">) {
  const t = useT();
  return (
    <>
      <Field label={t("Title of the task")} className="col-span-full">
        {(control) => (
          <TemplateField
            value={step.title}
            onChange={(title) => set({ title })}
            references={references}
            maxLength={300}
            {...control}
          />
        )}
      </Field>
      <Field label={t("Details")} className="col-span-full">
        {(control) => (
          <TemplateField
            isLong
            value={step.description ?? ""}
            onChange={(description) => set({ description })}
            references={references}
            maxLength={4000}
            {...control}
          />
        )}
      </Field>
      <ClientInput
        value={step.client_input}
        onChange={(client_input) => set({ client_input })}
        inputs={inputs}
        none={t("No client")}
      />
      <Field label={t("Team")}>
        {(control) => (
          <TeamSelect
            value={step.team_id ?? null}
            onChange={(team_id) => set({ team_id })}
            none={step.client_input ? t("The team of the client") : t("The team of whoever starts it")}
            {...control}
          />
        )}
      </Field>
      <Field label={t("Assigned to")}>
        {(control) => (
          <Select
            value={step.assignee ?? NONE}
            onChange={(assignee) => set({ assignee: assignee === NONE ? null : assignee })}
            options={[
              { value: NONE, label: t("Nobody") },
              { value: "starter", label: t("Whoever starts it") },
              ...people(inputs),
            ]}
            {...control}
          />
        )}
      </Field>
      <Field label={t("Due after so many days")}>
        {(control) => (
          <Input
            type="number"
            min={0}
            max={365}
            placeholder={t("No date")}
            value={step.due_in_days ?? ""}
            onChange={(event) =>
              set({
                due_in_days:
                  event.target.value === ""
                    ? null
                    : Math.min(365, Math.max(0, Math.round(Number(event.target.value)))),
              })
            }
            {...control}
          />
        )}
      </Field>
      <Field label={t("Priority")}>
        {(control) => (
          <Select
            value={step.priority ?? "normal"}
            onChange={(priority) => set({ priority: priority as TaskPriority })}
            options={options(t, TASK_PRIORITY)}
            {...control}
          />
        )}
      </Field>
      <Field label={t("Kind")}>
        {(control) => (
          <Select
            value={step.kind ?? "internal"}
            onChange={(kind) => set({ kind: kind as TaskKind })}
            options={options(t, TASK_KIND)}
            {...control}
          />
        )}
      </Field>
    </>
  );
}

function NotifyFields({ step, set, definition: { inputs }, references }: StepProps<"notify">) {
  const t = useT();
  return (
    <>
      <Field label={t("notify::Who")}>
        {(control) => (
          <Select
            value={step.to ?? "starter"}
            onChange={(to) => set({ to })}
            options={[
              { value: "starter", label: t("Whoever starts it") },
              { value: "account_manager", label: t("The account manager") },
              { value: "team", label: t("A whole team") },
              ...people(inputs),
            ]}
            {...control}
          />
        )}
      </Field>
      {step.to === "team" && (
        <Field label={t("Team")}>
          {(control) => (
            <TeamSelect value={step.team_id ?? null} onChange={(team_id) => set({ team_id })} {...control} />
          )}
        </Field>
      )}
      {step.to === "account_manager" && (
        <ClientInput
          value={step.client_input}
          onChange={(client_input) => set({ client_input })}
          inputs={inputs}
        />
      )}
      <Field label={t("Headline")} className="col-span-full">
        {(control) => (
          <TemplateField
            value={step.title}
            onChange={(title) => set({ title })}
            references={references}
            maxLength={300}
            {...control}
          />
        )}
      </Field>
      <Field label={t("Message")} className="col-span-full">
        {(control) => (
          <TemplateField
            isLong
            value={step.message ?? ""}
            onChange={(message) => set({ message })}
            references={references}
            maxLength={4000}
            {...control}
          />
        )}
      </Field>
    </>
  );
}

function NoteFields({ step, set, definition: { inputs }, references }: StepProps<"add_note">) {
  const t = useT();
  return (
    <>
      <ClientInput
        value={step.client_input}
        onChange={(client_input) => set({ client_input: client_input ?? "" })}
        inputs={inputs}
      />
      <Field label={t("Note")} className="col-span-full">
        {(control) => (
          <TemplateField
            isLong
            value={step.note}
            onChange={(note) => set({ note })}
            references={references}
            maxLength={2000}
            {...control}
          />
        )}
      </Field>
    </>
  );
}

function WebhookFields({ step, set, references }: StepProps<"webhook">) {
  const t = useT();
  // The order and the names while somebody types. In the definition two fields cannot have the same name.
  const [rows, setRows] = useState(() => Object.entries(step.data ?? {}));
  const change = (next: [string, string][]) => {
    setRows(next);
    set({ data: Object.fromEntries(next.filter(([name]) => name)) });
  };
  return (
    <>
      <Field
        label={t("Address")}
        hint={t(
          "It has to begin with https://. The call is signed, so the other side can check that it comes from here.",
        )}
        className="col-span-full"
      >
        {(control) => (
          <Input
            type="url"
            maxLength={2000}
            placeholder="https://"
            value={step.url}
            onChange={(event) => set({ url: event.target.value.trim() })}
            {...control}
          />
        )}
      </Field>
      <fieldset className="col-span-full grid gap-2">
        <legend className="mb-1.5 text-sm font-semibold">{t("Data to send")}</legend>
        {rows.map(([name, text], index) => (
          <div
            key={index}
            className="grid grid-cols-[10rem_minmax(0,1fr)_auto] gap-2 max-sm:grid-cols-[1fr_auto]"
          >
            <Input
              aria-label={t("Name of field {number}", { number: index + 1 })}
              placeholder="name"
              maxLength={40}
              value={name}
              onChange={(event) =>
                change(rows.with(index, [event.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "_"), text]))
              }
              className="font-mono"
            />
            <div className="max-sm:order-3 max-sm:col-span-2">
              <TemplateField
                aria-label={t("Value of field {number}", { number: index + 1 })}
                value={text}
                onChange={(next) => change(rows.with(index, [name, next]))}
                references={references}
                maxLength={2000}
              />
            </div>
            <Button
              variant="ghost"
              size="icon"
              aria-label={t("Remove field {number}", { number: index + 1 })}
              onClick={() => change(rows.toSpliced(index, 1))}
            >
              <XIcon />
            </Button>
          </div>
        ))}
        <Button
          variant="outline"
          size="sm"
          onClick={() => change([...rows, ["", ""]])}
          className="justify-self-start"
        >
          <PlusIcon /> {t("Add a field")}
        </Button>
      </fieldset>
    </>
  );
}

function Condition({
  step,
  inputs,
  onChange,
}: {
  step: WorkflowStep;
  inputs: Definition["inputs"];
  onChange: (only_if: WorkflowStep["only_if"]) => void;
}) {
  const t = useT();
  const known = inputs.filter(({ key }) => key);
  const chosen = known.find(({ key }) => key === step.only_if?.input);
  if (!known.length) return null;
  return (
    <>
      <Field label={t("When")}>
        {(control) => (
          <Select
            value={step.only_if?.input ?? NONE}
            onChange={(input) =>
              onChange(
                input === NONE
                  ? null
                  : { input, equals: known.find(({ key }) => key === input)?.options[0] ?? "" },
              )
            }
            options={[
              { value: NONE, label: t("Always") },
              ...known.map(({ key, label }) => ({
                value: key,
                label: t("Only if “{label}” is …", { label }),
              })),
            ]}
            {...control}
          />
        )}
      </Field>
      {step.only_if && (
        <Field label={t("… this")}>
          {(control) =>
            chosen?.type === "choice" ? (
              <Select
                value={step.only_if!.equals}
                onChange={(equals) => onChange({ input: chosen.key, equals })}
                placeholder={t("Please choose")}
                options={chosen.options.filter(Boolean).map((one) => ({ value: one, label: one }))}
                {...control}
              />
            ) : (
              <Input
                maxLength={120}
                value={step.only_if!.equals}
                onChange={(event) => onChange({ input: step.only_if!.input, equals: event.target.value })}
                {...control}
              />
            )
          }
        </Field>
      )}
    </>
  );
}
