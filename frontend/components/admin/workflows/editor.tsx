"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CopyIcon, Trash2Icon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { definitionOf, NEW, toInput, type Definition } from "@/components/admin/workflows/definition";
import { InputsEditor } from "@/components/admin/workflows/inputs";
import { StepsEditor } from "@/components/admin/workflows/steps";
import { useT } from "@/components/language";
import {
  FormError,
  Loading,
  Overtaken,
  Page,
  PageHeader,
  Problem,
  Sheet,
  SheetHeader,
} from "@/components/page";
import { TeamSelect } from "@/components/pickers";
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Toggle } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useWorkflowDefinition } from "@/lib/admin";
import { api, unwrap } from "@/lib/api-client";
import { isSame } from "@/lib/changes";
import { copyText } from "@/lib/clipboard";
import { useDraftOf, useDrafts } from "@/lib/drafts";
import { FROM_ROLE, options } from "@/lib/labels";
import { notify } from "@/lib/notify";
import { hasFailed, useSaving } from "@/lib/queries";
import type { Role, Workflow } from "@/types";

const LIST = "/admin/workflows";
const AFFECTED = ["workflows", "workflow", "audit"];

export function WorkflowEditor({ id }: { id: string | null }) {
  const t = useT();
  const workflow = useWorkflowDefinition(id);
  if (id && hasFailed(workflow))
    return (
      <Page>
        <PageHeader title={t("Workflow")} back={{ href: LIST, label: t("Workflows") }} />
        <Problem error={workflow.error} retry={() => void workflow.refetch()} />
      </Page>
    );
  if (id && !workflow.data) return <Loading className="mx-auto max-w-3xl pt-10" />;
  return <Editor workflow={workflow.data ?? null} />;
}

/** What somebody has changed, and on what basis: a colleague may have saved something else meanwhile. */
type Edited = { definition: Definition; basis: string };

const draftOf = (id: string | undefined) => `admin/workflow/${id ?? "new"}`;

function Editor({ workflow }: { workflow: Workflow | null }) {
  const t = useT();
  const router = useRouter();
  const queries = useQueryClient();
  const drafts = useDrafts();
  const [edited, setEdited] = useDraftOf<Edited>(draftOf(workflow?.id));
  const [dialog, setDialog] = useState<"delete" | { secret: string } | null>(null);
  const saved = workflow ? definitionOf(workflow) : NEW;
  const basis = workflow?.basis ?? "";
  const definition = edited?.definition ?? saved;
  const isDirty = !isSame(definition, saved);
  const set = (change: Partial<Definition>) =>
    setEdited((now) => ({
      definition: { ...(now?.definition ?? saved), ...change },
      basis: now?.basis ?? basis,
    }));

  const save = useSaving(
    async (sent: Edited) => {
      const body = toInput(sent.definition);
      if (workflow)
        return {
          workflow: await unwrap(
            api.PUT("/api/v1/admin/workflows/{workflow_id}", {
              params: { path: { workflow_id: workflow.id } },
              // What is there now, and not what it was when they began: the page has told them about that.
              body: { ...body, basis },
            }),
          ),
          secret: null,
        };
      const created = await unwrap(api.POST("/api/v1/admin/workflows", { body }));
      return { workflow: created, secret: created.signing_secret };
    },
    AFFECTED,
    {
      meta: { quiet: true },
      onSuccess: ({ workflow: now, secret }, sent) => {
        queries.setQueryData<Workflow>(["workflow", now.id], now);
        const later = drafts.get<Edited>(draftOf(workflow?.id));
        setEdited(undefined);
        // What has been written while it was being saved comes on top of it.
        if (later && later !== sent) drafts.set(draftOf(now.id), { ...later, basis: now.basis });
        notify.success(now.is_active ? t("Saved. It can be started now.") : t("Saved. It is switched off."));
        if (secret && sent.definition.steps.some(({ type }) => type === "webhook")) setDialog({ secret });
        else if (!workflow) router.replace(`${LIST}/${now.id}`);
      },
    },
  );
  const isOvertaken = edited !== undefined && isDirty && !save.isPending && edited.basis !== basis;
  const rotate = useSaving(
    (workflow_id: string) =>
      unwrap(api.POST("/api/v1/admin/workflows/{workflow_id}/secret", { params: { path: { workflow_id } } })),
    ["audit"],
    { onSuccess: ({ signing_secret }) => setDialog({ secret: signing_secret }) },
  );
  const remove = useSaving(
    (workflow_id: string) =>
      unwrap(api.DELETE("/api/v1/admin/workflows/{workflow_id}", { params: { path: { workflow_id } } })),
    AFFECTED,
    {
      meta: { quiet: true },
      onSuccess: () => {
        setEdited(undefined);
        router.push(LIST);
      },
    },
  );

  useEffect(() => {
    if (!isDirty) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [isDirty]);

  const missing =
    definition.name.trim().length < 3
      ? t("It needs a name.")
      : definition.steps.length === 0
        ? t("It needs at least one step.")
        : null;
  const canSave = isDirty && !missing && !save.isPending;

  return (
    <Page wide className="pb-0">
      <div className="grid max-w-3xl gap-5">
        <PageHeader
          back={{ href: LIST, label: t("Workflows") }}
          title={workflow?.name ?? t("New workflow")}
          actions={
            workflow && (
              <Button variant="ghost" onClick={() => setDialog("delete")} className="text-destructive">
                <Trash2Icon /> {t("Delete")}
              </Button>
            )
          }
        />
        <Sheet className="grid gap-4 p-4 sm:grid-cols-2">
          <Field label={t("Name")} className="col-span-full">
            {(control) => (
              <Input
                autoFocus={!workflow}
                maxLength={120}
                placeholder={t("Employee leaves a client")}
                value={definition.name}
                onChange={(event) => set({ name: event.target.value })}
                {...control}
              />
            )}
          </Field>
          <Field
            label={t("What it is good for")}
            hint={t("The assistant reads this, too, to find the right workflow.")}
            className="col-span-full"
          >
            {(control) => (
              <Textarea
                maxLength={1000}
                value={definition.description}
                onChange={(event) => set({ description: event.target.value })}
                {...control}
              />
            )}
          </Field>
          <Field label={t("Who may start it")}>
            {(control) => (
              <Select
                value={definition.min_role}
                onChange={(role) => set({ min_role: role as Role })}
                options={options(t, FROM_ROLE)}
                {...control}
              />
            )}
          </Field>
          <Field label={t("Only for a team")}>
            {(control) => (
              <TeamSelect
                value={definition.team_id}
                onChange={(team_id) => set({ team_id })}
                none={t("No, for all teams")}
                {...control}
              />
            )}
          </Field>
          <div className="col-span-full">
            <Toggle
              label={t("workflow::In use")}
              hint={t("Switched off, nobody can start it. What is already running goes on.")}
              checked={definition.is_active}
              onChange={(is_active) => set({ is_active })}
            />
          </div>
        </Sheet>
        <InputsEditor inputs={definition.inputs} onChange={(inputs) => set({ inputs })} />
        <StepsEditor
          // A field of a web address keeps rows of its own. After saving it begins again.
          key={workflow?.version ?? 0}
          definition={definition}
          onChange={(steps) => set({ steps })}
        />
        {workflow && workflow.steps.some(({ type }) => type === "webhook") && (
          <Sheet>
            <SheetHeader
              title={t("Signature")}
              description={t(
                "Every call to another system is signed with a secret, so that the other side can recognize a forged one. The secret is only shown when it is made.",
              )}
              actions={
                <Button
                  variant="outline"
                  size="sm"
                  aria-disabled={rotate.isPending}
                  onClick={() => rotate.mutate(workflow.id)}
                >
                  {t("Make a new one")}
                </Button>
              }
            />
          </Sheet>
        )}
      </div>
      <div className="sticky bottom-0 z-10 -mx-4 grid gap-2 border-t bg-background px-4 py-3 text-sm sm:-mx-6 sm:px-6">
        <FormError error={isOvertaken ? null : save.error} />
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <p className="min-w-0 flex-1 basis-48">
            {isDirty ? (
              <strong>
                {t("Not saved yet.")} {missing}
              </strong>
            ) : (
              <span className="text-muted-foreground">{t("No changes.")}</span>
            )}
            {isOvertaken && <Overtaken />}
          </p>
          <div className="flex flex-wrap gap-2">
            {isDirty && (
              <Button
                variant="ghost"
                onClick={() => {
                  setEdited(undefined);
                  save.reset();
                }}
              >
                {t("Discard")}
              </Button>
            )}
            <Button aria-disabled={!canSave} onClick={() => edited && save.mutate(edited)}>
              {save.isPending ? t("Saving…") : t("Save")}
            </Button>
          </div>
        </div>
      </div>

      <Dialog
        open={dialog !== null}
        onOpenChange={(open) => {
          if (open) return;
          setDialog(null);
          if (!workflow && save.data) router.replace(`${LIST}/${save.data.workflow.id}`);
        }}
      >
        {dialog === "delete" && workflow && (
          <DialogContent
            title={t("Delete this workflow?")}
            description={t(
              "Nobody can start “{name}” anymore, and its runs disappear from the list. What they created stays.",
              { name: workflow.name },
            )}
          >
            {remove.error && (
              <DialogBody>
                <FormError error={remove.error} />
              </DialogBody>
            )}
            <DialogFooter className="border-t-0">
              <DialogClose asChild>
                <Button variant="ghost">{t("Keep it")}</Button>
              </DialogClose>
              <Button
                variant="destructive"
                aria-disabled={remove.isPending}
                onClick={() => remove.mutate(workflow.id)}
              >
                {t("Delete")}
              </Button>
            </DialogFooter>
          </DialogContent>
        )}
        {dialog !== null && dialog !== "delete" && (
          <DialogContent
            title={t("The secret for the signature")}
            description={t("Copy it now and enter it in the other system. It cannot be shown again.")}
          >
            <DialogBody className="flex gap-2">
              <Input
                readOnly
                aria-label={t("Secret")}
                value={dialog.secret}
                onFocus={(event) => event.target.select()}
                className="font-mono"
              />
              <Button
                variant="outline"
                onClick={() => void copyText(dialog.secret, t("The secret is copied."))}
              >
                <CopyIcon /> {t("Copy")}
              </Button>
            </DialogBody>
            <DialogFooter>
              <DialogClose asChild>
                <Button>{t("button::Done")}</Button>
              </DialogClose>
            </DialogFooter>
          </DialogContent>
        )}
      </Dialog>
    </Page>
  );
}
