"use client";

import { ArrowDownIcon, ArrowUpIcon, PlusIcon, XIcon } from "lucide-react";

import { INPUT_TYPE, keyFor, type Definition } from "@/components/admin/workflows/definition";
import { useT } from "@/components/language";
import { Empty, Sheet, SheetHeader } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Field, Toggle } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { options } from "@/lib/labels";

type Inputs = Definition["inputs"];
type OneInput = Inputs[number];

const MOST = 15;

/** What the person who starts it has to say. The assistant asks for the same things. */
export function InputsEditor({ inputs, onChange }: { inputs: Inputs; onChange: (inputs: Inputs) => void }) {
  const t = useT();
  const add = () =>
    onChange([...inputs, { key: "", label: "", type: "text", required: true, help: "", options: [] }]);
  const swap = (index: number, other: number) =>
    onChange(inputs.with(index, inputs[other]!).with(other, inputs[index]!));
  return (
    <Sheet>
      <SheetHeader
        title={t("What it needs to know")}
        description={t("Whoever starts it fills this in, and the assistant asks for it.")}
        className="border-b"
      />
      {inputs.length === 0 && <Empty title={t("questions::Nothing")} className="pt-8 pb-2" />}
      <ol>
        {inputs.map((input, index) => (
          <li key={index} className="border-b p-4">
            <One
              input={input}
              onChange={(next) => onChange(inputs.with(index, next))}
              onNamed={() => {
                if (!input.key && input.label.trim())
                  onChange(
                    inputs.with(index, {
                      ...input,
                      key: keyFor(
                        input.label,
                        inputs.map(({ key }) => key),
                      ),
                    }),
                  );
              }}
              onUp={index > 0 ? () => swap(index, index - 1) : undefined}
              onDown={index < inputs.length - 1 ? () => swap(index, index + 1) : undefined}
              onRemove={() => onChange(inputs.toSpliced(index, 1))}
            />
          </li>
        ))}
      </ol>
      {inputs.length < MOST && (
        <div className="p-4">
          <Button variant="outline" size="sm" onClick={add}>
            <PlusIcon /> {t("Add a question")}
          </Button>
        </div>
      )}
    </Sheet>
  );
}

function One({
  input,
  onChange,
  onNamed,
  onUp,
  onDown,
  onRemove,
}: {
  input: OneInput;
  onChange: (input: OneInput) => void;
  onNamed: () => void;
  onUp?: () => void;
  onDown?: () => void;
  onRemove: () => void;
}) {
  const t = useT();
  const set = (change: Partial<OneInput>) => onChange({ ...input, ...change });
  const name = input.label || t("this question");
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="col-span-full flex items-end justify-end gap-1 max-sm:flex-wrap-reverse">
        <Field label={t("Question")} className="flex-1 max-sm:basis-full">
          {(control) => (
            <Input
              autoFocus={!input.key && !input.label}
              maxLength={120}
              placeholder={t("Who leaves?")}
              value={input.label}
              onChange={(event) => set({ label: event.target.value })}
              onBlur={onNamed}
              {...control}
            />
          )}
        </Field>
        <Move what={name} onUp={onUp} onDown={onDown} onRemove={onRemove} />
      </div>
      <Field label={t("question::Answer")}>
        {(control) => (
          <Select
            value={input.type}
            onChange={(type) => set({ type: type as OneInput["type"] })}
            options={options(t, INPUT_TYPE)}
            {...control}
          />
        )}
      </Field>
      <Field label={t("Help below it (optional)")}>
        {(control) => (
          <Input
            maxLength={300}
            value={input.help}
            onChange={(event) => set({ help: event.target.value })}
            {...control}
          />
        )}
      </Field>
      {input.type === "choice" && (
        <Field label={t("Options, one in each line")} className="col-span-full">
          {(control) => (
            <Textarea
              value={input.options.join("\n")}
              onChange={(event) => set({ options: event.target.value.split("\n") })}
              // Empty lines are only cleaned up at the end, or nobody could begin a new one.
              onBlur={() => set({ options: input.options.map((one) => one.trim()).filter(Boolean) })}
              {...control}
            />
          )}
        </Field>
      )}
      <div className="col-span-full">
        <Toggle
          label={t("It has to be answered")}
          checked={input.required}
          onChange={(required) => set({ required })}
        />
      </div>
    </div>
  );
}

/** The keys to move something up and down in a list, and to take it out. */
export function Move({
  what,
  onUp,
  onDown,
  onRemove,
}: {
  what: string;
  onUp?: () => void;
  onDown?: () => void;
  onRemove: () => void;
}) {
  const t = useT();
  return (
    <div className="flex">
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("Move up: {what}", { what })}
        aria-disabled={!onUp}
        onClick={onUp}
      >
        <ArrowUpIcon />
      </Button>
      <Button
        variant="ghost"
        size="icon"
        aria-label={t("Move down: {what}", { what })}
        aria-disabled={!onDown}
        onClick={onDown}
      >
        <ArrowDownIcon />
      </Button>
      <Button variant="ghost" size="icon" aria-label={t("Remove: {what}", { what })} onClick={onRemove}>
        <XIcon />
      </Button>
    </div>
  );
}
