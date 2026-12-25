"use client";

import { ChevronDownIcon, PlusIcon, XIcon } from "lucide-react";
import { useState } from "react";

import { EFFORT, type Form } from "@/components/admin/assistant/config";
import { useT } from "@/components/language";
import { Sheet, SheetHeader } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useConnection, useToolMatrix } from "@/lib/admin";
import { options } from "@/lib/labels";
import { cn } from "@/lib/utils";
import { tooLong } from "@/lib/validation";
import type { Effort } from "@/types";

const DEFAULT = "default";
const MOST_SUGGESTIONS = 8;

type Props = { form: Form; change: (change: Partial<Form>) => void };

export function ConfigForm({ form, change }: Props) {
  const t = useT();
  return (
    <div className="grid min-w-0 gap-5">
      <Sheet>
        <SheetHeader
          title={t("Instructions")}
          description={t(
            "What the assistant should know about its work, and how it should behave. Markdown works.",
          )}
          className="border-b"
        />
        <div className="grid gap-5 p-4">
          <Prompt
            label={t("For everything")}
            value={form.system_prompt}
            onChange={(system_prompt) => change({ system_prompt })}
            limit="prompt"
            className="min-h-72"
          />
          <Prompt
            label={t("In addition, when somebody talks")}
            hint={t("Spoken answers should be short, without lists and links.")}
            value={form.voice_prompt}
            onChange={(voice_prompt) => change({ voice_prompt })}
            limit="voicePrompt"
            className="min-h-32"
          />
        </div>
      </Sheet>
      <Models form={form} change={change} />
      <Suggestions form={form} change={change} />
      <Descriptions form={form} change={change} />
    </div>
  );
}

function Prompt({
  label,
  hint,
  value,
  onChange,
  limit,
  className,
}: {
  label: string;
  hint?: string;
  value: string;
  onChange: (value: string) => void;
  limit: "prompt" | "voicePrompt";
  className: string;
}) {
  const t = useT();
  return (
    <Field label={label} hint={hint} error={tooLong(t, value, limit)}>
      {(control) => (
        <Textarea
          spellCheck
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className={cn("max-h-[60vh] font-mono text-[0.8rem] pointer-coarse:text-[1rem]", className)}
          {...control}
        />
      )}
    </Field>
  );
}

function Models({ form, change }: Props) {
  const t = useT();
  const connection = useConnection().data;
  const models = (chosen: string | null) => {
    const known = connection?.models ?? [];
    const names = known.map(({ name }) => name);
    return [
      {
        value: DEFAULT,
        label: connection?.default_model
          ? t("Default ({model})", { model: connection.default_model })
          : t("model::Default"),
      },
      ...known.map(({ name, input_price, output_price }) => ({
        value: name,
        label: name,
        detail:
          input_price !== null && output_price !== null
            ? `${t.dollars(input_price)} / ${t.dollars(output_price)}`
            : undefined,
      })),
      // One that was chosen while another provider was connected.
      ...(chosen && !names.includes(chosen)
        ? [{ value: chosen, label: chosen, detail: t("not known here") }]
        : []),
    ];
  };
  const whole = (text: string, most: number) => Math.min(most, Math.max(1, Math.round(Number(text) || 1)));
  return (
    <Sheet>
      <SheetHeader
        title={t("Model")}
        description={t(
          "Prices are in US dollars for a million tokens, read and written. A thorough model thinks longer before it answers.",
        )}
        className="border-b"
      />
      <div className="grid gap-4 p-4 sm:grid-cols-2">
        <Field label={t("Model")}>
          {(control) => (
            <Select
              value={form.model ?? DEFAULT}
              onChange={(model) => change({ model: model === DEFAULT ? null : model })}
              options={models(form.model)}
              {...control}
            />
          )}
        </Field>
        <Field label={t("Thoroughness")}>
          {(control) => (
            <Select
              value={form.effort}
              onChange={(effort) => change({ effort: effort as Effort })}
              options={options(t, EFFORT)}
              {...control}
            />
          )}
        </Field>
        <Field label={t("Model for talking")}>
          {(control) => (
            <Select
              value={form.voice_model ?? DEFAULT}
              onChange={(model) => change({ voice_model: model === DEFAULT ? null : model })}
              options={models(form.voice_model)}
              {...control}
            />
          )}
        </Field>
        <Field
          label={t("Thoroughness when talking")}
          hint={t("People wait in silence, so less is often better.")}
        >
          {(control) => (
            <Select
              value={form.voice_effort}
              onChange={(effort) => change({ voice_effort: effort as Effort })}
              options={options(t, EFFORT)}
              {...control}
            />
          )}
        </Field>
        <Field
          label={t("Most steps for one answer")}
          hint={t("Each step is one call to the model. At the limit, the assistant stops and says so.")}
        >
          {(control) => (
            <Input
              type="number"
              min={1}
              max={30}
              value={form.max_steps}
              onChange={(event) => change({ max_steps: whole(event.target.value, 30) })}
              {...control}
            />
          )}
        </Field>
        <Field
          label={t("Longest answer, in tokens")}
          hint={t("From {least} to {most}, with everything the model thinks.", {
            least: t.number(1000),
            most: t.number(64000),
          })}
        >
          {(control) => (
            <Input
              type="number"
              min={1000}
              max={64000}
              step={1000}
              defaultValue={form.max_output_tokens}
              key={form.max_output_tokens}
              // Only when somebody has finished typing: on the way to 16000 there is also a 1.
              onBlur={(event) =>
                change({ max_output_tokens: Math.max(1000, whole(event.target.value, 64_000)) })
              }
              {...control}
            />
          )}
        </Field>
      </div>
    </Sheet>
  );
}

function Suggestions({ form: { suggestions }, change }: Props) {
  const t = useT();
  const set = (next: string[]) => change({ suggestions: next });
  return (
    <Sheet>
      <SheetHeader
        title={t("Suggestions")}
        description={t(
          "Shown when somebody begins a new chat. One that ends with “…” goes into the message field, to be finished there.",
        )}
        className="border-b"
      />
      <ol className="grid gap-2 p-4">
        {suggestions.map((suggestion, index) => (
          <li key={index} className="flex items-center gap-2">
            <Input
              aria-label={t("Suggestion {number}", { number: index + 1 })}
              maxLength={120}
              value={suggestion}
              autoFocus={suggestion === ""}
              onChange={(event) => set(suggestions.with(index, event.target.value))}
            />
            <Button
              variant="ghost"
              size="icon"
              aria-label={t("Remove suggestion {number}", { number: index + 1 })}
              onClick={() => set(suggestions.toSpliced(index, 1))}
            >
              <XIcon />
            </Button>
          </li>
        ))}
        {suggestions.length < MOST_SUGGESTIONS && (
          <li>
            <Button variant="outline" size="sm" onClick={() => set([...suggestions, ""])}>
              <PlusIcon /> {t("Add a suggestion")}
            </Button>
          </li>
        )}
      </ol>
    </Sheet>
  );
}

function Descriptions({ form: { tool_descriptions }, change }: Props) {
  const t = useT();
  const tools = useToolMatrix().data?.tools ?? [];
  const [open, setOpen] = useState<string | null>(null);
  const set = (tool: string, text: string | undefined) => {
    const rest = Object.fromEntries(Object.entries(tool_descriptions).filter(([name]) => name !== tool));
    change({ tool_descriptions: text === undefined ? rest : { ...rest, [tool]: text } });
  };
  return (
    <Sheet>
      <SheetHeader
        title={t("What it knows about its tools")}
        description={t(
          "The model reads these descriptions to decide which tool fits. Who may use a tool is set under Permissions.",
        )}
        className="border-b"
      />
      <ul>
        {tools.map(({ name, title, description }) => {
          const own = tool_descriptions[name];
          const isOpen = open === name;
          return (
            <li key={name} className="border-b last:border-b-0">
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() => setOpen(isOpen ? null : name)}
                className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm hover:bg-secondary/60 focus-visible:-outline-offset-2"
              >
                <span className="font-semibold">{title}</span>
                {own !== undefined && (
                  <span className="text-xs font-semibold text-primary">{t("Changed")}</span>
                )}
                <span className="ml-auto min-w-0 truncate font-mono text-xs text-muted-foreground max-sm:hidden">
                  {name}
                </span>
                <ChevronDownIcon
                  aria-hidden
                  className={cn(
                    "size-4 shrink-0 text-muted-foreground transition-transform max-sm:ml-auto",
                    isOpen && "rotate-180",
                  )}
                />
              </button>
              {isOpen && (
                <div className="grid gap-2 px-4 pb-4">
                  <Textarea
                    aria-label={t("Description of “{title}”", { title })}
                    maxLength={2000}
                    value={own ?? description}
                    onChange={(event) =>
                      set(name, event.target.value === description ? undefined : event.target.value)
                    }
                    className="min-h-28"
                  />
                  {own !== undefined && (
                    <Button
                      variant="link"
                      size="sm"
                      onClick={() => set(name, undefined)}
                      className="justify-self-start"
                    >
                      {t("Back to the built-in description")}
                    </Button>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </Sheet>
  );
}
