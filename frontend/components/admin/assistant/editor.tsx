"use client";

import { useQueryClient } from "@tanstack/react-query";
import { EllipsisIcon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { Changes } from "@/components/admin/assistant/changes";
import { changesBetween, formOf, type Form } from "@/components/admin/assistant/config";
import { ConfigForm } from "@/components/admin/assistant/form";
import { TryIt } from "@/components/admin/assistant/try-it";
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
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { useAssistantVersion, useAssistantVersions, useToolMatrix } from "@/lib/admin";
import { api, unwrap } from "@/lib/api-client";
import { useDraftOf } from "@/lib/drafts";
import { notify } from "@/lib/notify";
import { hasFailed, useSaving } from "@/lib/queries";
import { useTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import { tooLong } from "@/lib/validation";
import type { AssistantConfig, AssistantConfigSummary } from "@/types";

const AFFECTED = ["assistant", "status", "audit"];

export function AssistantEditor() {
  const t = useT();
  const versions = useAssistantVersions();
  const published = versions.data?.find(({ status }) => status === "published");
  const draft = versions.data?.find(({ status }) => status === "draft");
  const inUse = useAssistantVersion(published?.version);
  const saved = useAssistantVersion(draft?.version);
  const error = versions.error ?? inUse.error ?? saved.error;
  // While another version is loading, everything stays as it was. Otherwise the first saved draft, or a new
  // version in use, would clear the page for a moment, and with it the answer to a test.
  const now: Loaded | null =
    versions.data && inUse.data && (!draft || saved.data)
      ? { versions: versions.data, inUse: inUse.data, draft: draft ? saved.data! : null }
      : null;
  const [last, setLast] = useState(now);
  if (now && !isSame(now, last)) setLast(now);
  const shown = now ?? last;
  if (error && !shown)
    return (
      <Page>
        <PageHeader title={t("Assistant")} />
        <Problem error={error} retry={() => void versions.refetch()} />
      </Page>
    );
  if (!shown) return <Loading className="mx-auto max-w-5xl pt-10" />;
  return <Editor {...shown} />;
}

type Loaded = {
  versions: AssistantConfigSummary[];
  inUse: AssistantConfig;
  /** Another version of it from the server means another beginning for the form. */
  draft: AssistantConfig | null;
};

const isSame = (a: Loaded, b: Loaded | null) =>
  b !== null && a.versions === b.versions && a.inUse === b.inUse && a.draft === b.draft;

/** What somebody has changed, and on what basis: a colleague may have saved something else meanwhile. */
type Edited = { form: Form; basis: string };
type Save = { note: string; edited: Edited | undefined };

function Editor({ versions, inUse, draft }: Loaded) {
  const t = useT();
  const queries = useQueryClient();
  const time = useTime();
  const tools = useToolMatrix().data?.tools ?? [];
  const titleOf = (name: string) => tools.find((tool) => tool.name === name)?.title ?? name;
  const start = draft ?? inUse;
  const [edited, setEdited] = useDraftOf<Edited>("admin/assistant");
  const [dialog, setDialog] = useState<"publish" | "discard" | null>(null);
  const form = edited?.form ?? formOf(start);
  const isDirty = edited !== undefined && changesBetween(t, formOf(start), form, titleOf).length > 0;
  const problem = tooLong(t, form.system_prompt, "prompt") ?? tooLong(t, form.voice_prompt, "voicePrompt");
  const canSave = !problem && form.system_prompt.trim().length >= 20;

  const change = useCallback(
    (part: Partial<Form>) =>
      setEdited((now) => ({
        form: { ...(now?.form ?? formOf(start)), ...part },
        basis: now?.basis ?? start.basis,
      })),
    [setEdited, start],
  );

  const save = useSaving(
    ({ note }: Save) =>
      unwrap(
        api.PUT("/api/v1/admin/assistant/draft", {
          body: {
            ...form,
            suggestions: form.suggestions.map((text) => text.trim()).filter((text) => text.length > 2),
            note,
            // What is there now, and not what it was when they began: the page has told them about that.
            basis: start.basis,
          },
        }),
      ),
    AFFECTED,
    {
      onSuccess: async (config, sent) => {
        // From now on the form begins with this draft. Until it is there, the form keeps what was written.
        queries.setQueryData(["assistant", "version", config.version], config);
        await queries.invalidateQueries({ queryKey: ["assistant", "versions"] });
        // What has been written while it was being saved comes on top of it.
        setEdited((now) => (now === sent.edited ? undefined : now && { ...now, basis: config.basis }));
      },
    },
  );
  const isOvertaken = isDirty && !save.isPending && edited.basis !== start.basis;
  const saveWith = (note: string) => save.mutateAsync({ note, edited });
  const discard = useSaving(
    (basis: string) => unwrap(api.DELETE("/api/v1/admin/assistant/draft", { params: { query: { basis } } })),
    AFFECTED,
    {
      onSuccess: () => {
        setEdited(undefined);
        setDialog(null);
      },
    },
  );

  // The browser asks before somebody closes the tab with changes that are not saved.
  useEffect(() => {
    if (!isDirty) return;
    const ask = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", ask);
    return () => window.removeEventListener("beforeunload", ask);
  }, [isDirty]);

  /** Which version to ask. What has been changed is saved as a draft first, or the test would be about something else. */
  async function prepare(): Promise<number> {
    if (isDirty) return (await saveWith(draft?.note ?? "")).version;
    return start.version;
  }

  return (
    <Page wide className="pb-0">
      <PageHeader
        title={t("Assistant")}
        description={
          inUse.version === 0
            ? t(
                "The built-in version is in use. Change it here, try it out, and then publish it for everybody.",
              )
            : inUse.published_by
              ? t("Version {number} is in use, published by {name} {time}.", {
                  number: inUse.version,
                  name: inUse.published_by.full_name,
                  time: time.ago(inUse.published_at!),
                })
              : t("Version {number} is in use.", { number: inUse.version })
        }
      />
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_24rem]">
        <ConfigForm form={form} change={change} />
        <div className="grid min-w-0 gap-5 lg:sticky lg:top-16 lg:max-h-[calc(100dvh-9rem)] lg:overflow-y-auto">
          <TryIt prepare={prepare} />
          <Versions
            versions={versions}
            inUse={inUse}
            hasDraft={draft !== null || isDirty}
            titleOf={titleOf}
          />
        </div>
      </div>

      {/* Always in sight, so that nobody wonders whether a change already counts. */}
      <div className="sticky bottom-0 z-10 -mx-4 flex flex-wrap items-center gap-x-4 gap-y-2 border-t bg-background px-4 py-3 text-sm sm:-mx-6 sm:px-6">
        <p className="min-w-0 flex-1 basis-48">
          {isDirty ? (
            <strong>{t("Not saved yet.")}</strong>
          ) : draft ? (
            t.rich("<strong>Draft of version {number}.</strong> Saved {time}, not in use yet.", {
              strong: (words) => <strong>{words}</strong>,
              number: draft.version,
              time: time.ago(draft.updated_at!),
            })
          ) : (
            <span className="text-muted-foreground">{t("No changes.")}</span>
          )}
          {isOvertaken && <Overtaken />}
          {problem && <span className="block text-destructive">{problem}</span>}
        </p>
        <div className="flex flex-wrap gap-2">
          {(isDirty || draft) && (
            <Button variant="ghost" onClick={() => setDialog("discard")}>
              {t("Discard")}
            </Button>
          )}
          <Button
            variant="outline"
            aria-disabled={!isDirty || !canSave || save.isPending}
            onClick={() => save.mutate({ note: draft?.note ?? "", edited })}
          >
            {save.isPending ? t("Saving…") : t("Save draft")}
          </Button>
          <Button aria-disabled={(!isDirty && !draft) || !canSave} onClick={() => setDialog("publish")}>
            {t("Publish…")}
          </Button>
        </div>
      </div>

      <Dialog open={dialog !== null} onOpenChange={(open) => !open && setDialog(null)}>
        {dialog === "publish" && (
          <Publish
            inUse={inUse}
            changes={changesBetween(t, formOf(inUse), form, titleOf)}
            note={draft?.note ?? ""}
            isOvertaken={isOvertaken}
            save={saveWith}
            onDone={() => setDialog(null)}
          />
        )}
        {dialog === "discard" && (
          <DialogContent
            title={draft && !isDirty ? t("Discard the draft?") : t("Discard your changes?")}
            description={
              isDirty && draft
                ? t("You go back to the draft as it was last saved. The version in use stays as it is.")
                : t("The version in use stays as it is.")
            }
          >
            <DialogFooter className="border-t-0">
              <DialogClose asChild>
                <Button variant="ghost">{t("Keep them")}</Button>
              </DialogClose>
              <Button
                variant="destructive"
                aria-disabled={discard.isPending}
                onClick={() => {
                  if (draft && !isDirty) return discard.mutate(draft.basis);
                  setEdited(undefined);
                  setDialog(null);
                }}
              >
                {t("Discard")}
              </Button>
            </DialogFooter>
          </DialogContent>
        )}
      </Dialog>
    </Page>
  );
}

function Publish({
  inUse,
  changes,
  note: known,
  isOvertaken,
  save,
  onDone,
}: {
  inUse: AssistantConfig;
  changes: ReturnType<typeof changesBetween>;
  note: string;
  isOvertaken: boolean;
  save: (note: string) => Promise<AssistantConfig>;
  onDone: () => void;
}) {
  const t = useT();
  const [note, setNote] = useState(known);
  const publish = useSaving(
    async () => {
      const { basis } = await save(note.trim());
      return unwrap(api.POST("/api/v1/admin/assistant/draft/publish", { body: { basis } }));
    },
    AFFECTED,
    {
      meta: { quiet: true },
      onSuccess: ({ version }) => {
        onDone();
        notify.success(t("Version {number} is in use now.", { number: version }));
      },
    },
  );
  return (
    <DialogContent
      title={t("Publish for everybody?")}
      description={
        inUse.version === 0
          ? t("From now on, every new answer uses it. You can go back to the built-in version at any time.")
          : t("From now on, every new answer uses it. You can go back to version {number} at any time.", {
              number: inUse.version,
            })
      }
      className="sm:max-w-2xl"
    >
      <DialogBody className="grid gap-5">
        <Field
          label={t("What is better in this version?")}
          hint={t("Your colleagues see it in the list of versions.")}
        >
          {(control) => (
            <Textarea
              autoFocus
              maxLength={300}
              value={note}
              onChange={(event) => setNote(event.target.value)}
              className="min-h-16"
              {...control}
            />
          )}
        </Field>
        <Changes changes={changes} />
        {isOvertaken ? <Overtaken /> : <FormError error={publish.error} />}
      </DialogBody>
      <DialogFooter>
        <DialogClose asChild>
          <Button variant="ghost">{t("Cancel")}</Button>
        </DialogClose>
        <Button aria-disabled={publish.isPending} onClick={() => publish.mutate(undefined)}>
          {publish.isPending ? t("Publishing…") : t("Publish")}
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}

function Versions({
  versions,
  inUse,
  hasDraft,
  titleOf,
}: {
  versions: AssistantConfigSummary[];
  inUse: AssistantConfig;
  hasDraft: boolean;
  titleOf: (tool: string) => string;
}) {
  const t = useT();
  const time = useTime();
  const [looking, setLooking] = useState<number | null>(null);
  return (
    <Sheet>
      <SheetHeader title={t("Versions")} className="border-b" />
      <ol>
        {versions.map((one) => (
          <li
            key={one.version}
            className={cn(
              "flex items-start gap-2 border-b px-4 py-2.5 text-sm last:border-b-0",
              one.status === "published" && "bg-secondary/60",
            )}
          >
            <div className="grid min-w-0 flex-1 gap-0.5">
              <p className="font-semibold">
                {one.version === 0 ? t("version::Built in") : t("Version {number}", { number: one.version })}
                {one.status !== "archived" && (
                  <span className="ml-2 text-xs text-primary">
                    {one.status === "published" ? t("version::In use") : t("version::Draft")}
                  </span>
                )}
              </p>
              {one.note && one.version !== 0 && <p className="wrap-anywhere">{one.note}</p>}
              <p className="text-xs text-muted-foreground">
                {one.version === 0
                  ? t("Comes with the application")
                  : [
                      (one.published_by ?? one.created_by)?.full_name,
                      (one.published_at ?? one.updated_at) && time.ago((one.published_at ?? one.updated_at)!),
                    ]
                      .filter(Boolean)
                      .join(", ")}
              </p>
            </div>
            {one.status === "archived" && (
              <Menu>
                <MenuTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    aria-label={
                      one.version === 0
                        ? t("More about the built-in version")
                        : t("More about version {number}", { number: one.version })
                    }
                    className="-mr-2"
                  >
                    <EllipsisIcon />
                  </Button>
                </MenuTrigger>
                <MenuContent>
                  <MenuItem onSelect={() => setLooking(one.version)}>{t("Compare, and use again")}</MenuItem>
                </MenuContent>
              </Menu>
            )}
          </li>
        ))}
      </ol>
      <Dialog open={looking !== null} onOpenChange={(open) => !open && setLooking(null)}>
        {looking !== null && (
          <Restore
            version={looking}
            inUse={inUse}
            hasDraft={hasDraft}
            titleOf={titleOf}
            onDone={() => setLooking(null)}
          />
        )}
      </Dialog>
    </Sheet>
  );
}

function Restore({
  version,
  inUse,
  hasDraft,
  titleOf,
  onDone,
}: {
  version: number;
  inUse: AssistantConfig;
  hasDraft: boolean;
  titleOf: (tool: string) => string;
  onDone: () => void;
}) {
  const t = useT();
  const old = useAssistantVersion(version);
  const restore = useSaving(
    () => unwrap(api.POST("/api/v1/admin/assistant/{version}/restore", { params: { path: { version } } })),
    AFFECTED,
    {
      meta: { quiet: true },
      onSuccess: (now) => {
        onDone();
        notify.success(
          version === 0
            ? t("Version {number} is in use now. It is a copy of the built-in version.", {
                number: now.version,
              })
            : t("Version {number} is in use now. It is a copy of version {old}.", {
                number: now.version,
                old: version,
              }),
        );
      },
    },
  );
  return (
    <DialogContent
      title={version === 0 ? t("The built-in version") : t("Version {number}", { number: version })}
      description={
        inUse.version === 0
          ? t("What would be different from the built-in version, which is in use now.")
          : t("What would be different from version {number}, which is in use now.", {
              number: inUse.version,
            })
      }
      className="sm:max-w-2xl"
    >
      <DialogBody className="grid gap-4">
        {old.data ? (
          <Changes changes={changesBetween(t, formOf(inUse), formOf(old.data), titleOf)} />
        ) : hasFailed(old) ? (
          <Problem error={old.error} />
        ) : (
          <Loading rows={4} />
        )}
        <FormError error={restore.error} />
        {hasDraft && (
          <p className="text-sm text-muted-foreground">
            {t("There are changes that are not published. Publish or discard them first.")}
          </p>
        )}
      </DialogBody>
      <DialogFooter>
        <DialogClose asChild>
          <Button variant="ghost">{t("button::Close")}</Button>
        </DialogClose>
        <Button aria-disabled={hasDraft || restore.isPending} onClick={() => restore.mutate(undefined)}>
          {t("Use it again")}
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}
