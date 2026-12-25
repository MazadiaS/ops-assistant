"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { useT } from "@/components/language";
import { FormError } from "@/components/page";
import { ClientPicker, PersonPicker } from "@/components/pickers";
import { Button } from "@/components/ui/button";
import { DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { api, unwrap } from "@/lib/api-client";
import { useSaving } from "@/lib/queries";
import type { InputField, WorkflowSummary } from "@/types";

type Named = { id: string; name: string };
type Value = string | Named | null;

/** The content of a dialog: what the workflow needs to know before it begins. */
export function StartWorkflow({ workflow }: { workflow: WorkflowSummary }) {
  const t = useT();
  const router = useRouter();
  const [values, setValues] = useState<Record<string, Value>>({});
  const [isChecked, setChecked] = useState(false);
  const start = useSaving(
    () =>
      unwrap(
        api.POST("/api/v1/workflows/{workflow_id}/runs", {
          params: { path: { workflow_id: workflow.id } },
          body: {
            inputs: Object.fromEntries(
              workflow.inputs.flatMap(({ key }) => {
                const text = textOf(values[key]);
                return text ? [[key, text]] : [];
              }),
            ),
          },
        }),
      ),
    ["runs"],
    { meta: { quiet: true }, onSuccess: (run) => router.push(`/workflows/runs/${run.id}`) },
  );
  const isMissing = (field: InputField) => field.required !== false && !textOf(values[field.key]);

  return (
    <DialogContent
      title={workflow.name}
      description={workflow.description}
      onPointerDownOutside={(event) => Object.keys(values).length > 0 && event.preventDefault()}
    >
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          setChecked(true);
          if (!workflow.inputs.some(isMissing) && !start.isPending) start.mutate(undefined);
        }}
        className="flex min-h-0 flex-col"
      >
        <DialogBody className="grid gap-4">
          {workflow.inputs.map((field, index) => (
            <Field
              key={field.key}
              label={field.required === false ? t("{label} (optional)", { label: field.label }) : field.label}
              hint={field.help || undefined}
              error={isChecked && isMissing(field) ? t("This is needed.") : undefined}
            >
              {(control) => (
                <Control
                  field={field}
                  value={values[field.key] ?? null}
                  onChange={(value) => setValues({ ...values, [field.key]: value })}
                  autoFocus={index === 0}
                  {...control}
                />
              )}
            </Field>
          ))}
          <div className="grid gap-1 text-sm">
            <p className="font-semibold">{t("What will happen")}</p>
            <ol className="list-decimal pl-5 text-muted-foreground">
              {workflow.step_names.map((name, index) => (
                <li key={index}>{name}</li>
              ))}
            </ol>
          </div>
          <FormError error={start.error} />
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={start.isPending}>
            {start.isPending ? t("Starting…") : t("Start")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}

const textOf = (value: Value | undefined) => (typeof value === "string" ? value.trim() : (value?.id ?? ""));

function Control({
  field,
  value,
  onChange,
  autoFocus,
  ...control
}: {
  field: InputField;
  value: Value;
  onChange: (value: Value) => void;
  autoFocus: boolean;
  id: string;
}) {
  const t = useT();
  const text = typeof value === "string" ? value : "";
  switch (field.type) {
    case "client":
      return (
        <ClientPicker
          value={value as Named | null}
          onChange={onChange}
          none={t("Choose a client")}
          {...control}
        />
      );
    case "person":
      return (
        <PersonPicker
          value={value as Named | null}
          onChange={onChange}
          none={t("Choose a colleague")}
          {...control}
        />
      );
    case "choice":
      return (
        <Select
          value={text}
          onChange={onChange}
          placeholder={t("Please choose")}
          options={(field.options ?? []).map((option) => ({ value: option, label: option }))}
          {...control}
        />
      );
    case "long_text":
      return (
        <Textarea
          autoFocus={autoFocus}
          maxLength={2000}
          value={text}
          onChange={(event) => onChange(event.target.value)}
          {...control}
        />
      );
    default:
      return (
        <Input
          autoFocus={autoFocus}
          type={field.type === "date" ? "date" : "text"}
          inputMode={field.type === "number" ? "decimal" : undefined}
          maxLength={300}
          value={text}
          onChange={(event) => onChange(event.target.value)}
          {...control}
        />
      );
  }
}
