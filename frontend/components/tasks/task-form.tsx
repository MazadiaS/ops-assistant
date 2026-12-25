"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { Controller, useForm } from "react-hook-form";

import { useT } from "@/components/language";
import { FormError } from "@/components/page";
import { ClientPicker, PersonPicker, TeamSelect } from "@/components/pickers";
import { Button } from "@/components/ui/button";
import { DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { api, unwrap } from "@/lib/api-client";
import { options, TASK_KIND, TASK_PRIORITY } from "@/lib/labels";
import { notify } from "@/lib/notify";
import { useSaving } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { LONGEST, optional, required, z } from "@/lib/validation";
import type { TaskKind, TaskPriority } from "@/types";

type Named = { id: string; name: string };

const schema = z.object({
  title: required("Please say in a few words what this is about.", LONGEST.title),
  description: optional(LONGEST.description),
  client: z.custom<Named | null>(),
  team: z.string().nullable(),
  kind: z.custom<TaskKind>(),
  priority: z.custom<TaskPriority>(),
  due: z.string(),
  assignee: z.custom<Named | null>(),
});

/** The content of a dialog. */
export function NewTask({ client = null, onDone }: { client?: Named | null; onDone: () => void }) {
  const t = useT();
  const router = useRouter();
  const { me } = useSession();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      title: "",
      description: "",
      client,
      team: me.teams[0]?.id ?? null,
      kind: "request" as TaskKind,
      priority: "normal" as TaskPriority,
      due: "",
      assignee: null as Named | null,
    },
  });
  const create = useSaving(
    (values: z.output<typeof schema>) =>
      unwrap(
        api.POST("/api/v1/tasks", {
          body: {
            title: values.title,
            description: values.description,
            kind: values.kind,
            priority: values.priority,
            due_on: values.due || null,
            client_id: values.client?.id ?? null,
            // A task for a client belongs to the team that looks after it.
            team_id: values.client ? null : values.team,
            assignee_id: values.assignee?.id ?? null,
          },
        }),
      ),
    ["tasks", "client", "clients", "activity"],
    {
      meta: { quiet: true },
      onSuccess: (task) => {
        onDone();
        notify.success(t("#{number} is created.", { number: task.number }), {
          action: { label: t("button::Open"), onClick: () => router.push(`/tasks/${task.number}`) },
        });
      },
    },
  );
  const { errors, isDirty } = form.formState;
  const hasClient = form.watch("client") !== null;

  return (
    <DialogContent
      title={t("New task")}
      // A click beside the dialog must not throw away what somebody has typed.
      onPointerDownOutside={(event) => isDirty && event.preventDefault()}
      className="sm:max-w-xl"
    >
      <form
        noValidate
        onSubmit={form.handleSubmit((values) => !create.isPending && create.mutate(values))}
        className="flex min-h-0 flex-col"
      >
        <DialogBody className="grid gap-4">
          <Field label={t("What is it about?")} error={errors.title?.message}>
            {(control) => <Input autoFocus {...control} {...form.register("title")} />}
          </Field>
          <Field label={t("Details")} error={errors.description?.message}>
            {(control) => (
              <Textarea
                placeholder={t("What happened, who is affected, what has been tried")}
                {...control}
                {...form.register("description")}
              />
            )}
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Controller
              name="client"
              control={form.control}
              render={({ field }) => (
                <Field label={t("Client")}>
                  {(control) => <ClientPicker value={field.value} onChange={field.onChange} {...control} />}
                </Field>
              )}
            />
            {!hasClient && (
              <Controller
                name="team"
                control={form.control}
                render={({ field }) => (
                  <Field label={t("Team")}>
                    {(control) => (
                      <TeamSelect value={field.value} onChange={field.onChange} isMineOnly {...control} />
                    )}
                  </Field>
                )}
              />
            )}
            <Controller
              name="assignee"
              control={form.control}
              render={({ field }) => (
                <Field label={t("Assigned to")}>
                  {(control) => <PersonPicker value={field.value} onChange={field.onChange} {...control} />}
                </Field>
              )}
            />
            <Controller
              name="kind"
              control={form.control}
              render={({ field }) => (
                <Field label={t("Kind")}>
                  {(control) => (
                    <Select
                      value={field.value}
                      onChange={field.onChange}
                      options={options(t, TASK_KIND)}
                      {...control}
                    />
                  )}
                </Field>
              )}
            />
            <Controller
              name="priority"
              control={form.control}
              render={({ field }) => (
                <Field label={t("Priority")}>
                  {(control) => (
                    <Select
                      value={field.value}
                      onChange={field.onChange}
                      options={options(t, TASK_PRIORITY)}
                      {...control}
                    />
                  )}
                </Field>
              )}
            />
            <Field label={t("Due")}>
              {(control) => <Input type="date" {...control} {...form.register("due")} />}
            </Field>
          </div>
          <FormError error={create.error} />
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={create.isPending}>
            {create.isPending ? t("Creating…") : t("Create task")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
