"use client";

import {
  DownloadIcon,
  EllipsisIcon,
  LockKeyholeIcon,
  PencilIcon,
  RotateCwIcon,
  Trash2Icon,
} from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Answers } from "@/components/answers";
import { EditArticle } from "@/components/knowledge/article";
import { AudienceFields, type Audience } from "@/components/knowledge/audience-fields";
import { DocumentStatus, readersOf } from "@/components/knowledge/marks";
import { useT } from "@/components/language";
import { AppLink } from "@/components/link-chip";
import { Markdown } from "@/components/markdown";
import {
  Empty,
  Facts,
  FormError,
  Loading,
  Overtaken,
  Page,
  PageHeader,
  Problem,
  Sheet,
} from "@/components/page";
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { api, messageOf, unwrap } from "@/lib/api-client";
import { changed, isOvertaken } from "@/lib/changes";
import { DOCUMENT_KIND } from "@/lib/labels";
import { notify } from "@/lib/notify";
import { hasFailed, useDocument, useSaving } from "@/lib/queries";
import { useTime } from "@/lib/time";
import { useTitle } from "@/lib/title";
import { cn } from "@/lib/utils";
import type { DocumentDetail } from "@/types";

export function DocumentPage({ id }: { id: string }) {
  const t = useT();
  const document = useDocument(id);
  if (hasFailed(document))
    return (
      <Page>
        <PageHeader title={t("Document")} back={{ href: "/knowledge", label: t("Knowledge") }} />
        <Problem error={document.error} retry={() => void document.refetch()} />
      </Page>
    );
  if (!document.data) return <Loading className="mx-auto max-w-4xl pt-10" />;
  return <Details document={document.data} />;
}

/** The browser gets a link that works for a minute, and downloads the file from there. */
async function download(id: string) {
  try {
    const { url } = await unwrap(
      api.GET("/api/v1/knowledge/{document_id}/download", { params: { path: { document_id: id } } }),
    );
    window.location.assign(url);
  } catch (error) {
    notify.error(messageOf(error));
  }
}

function Details({ document }: { document: DocumentDetail }) {
  const t = useT();
  const time = useTime();
  const path = { document_id: document.id };
  const [dialog, setDialog] = useState<"text" | "readers" | "delete" | null>(null);
  useTitle(document.title);
  const again = useSaving(
    () => unwrap(api.POST("/api/v1/knowledge/{document_id}/reprocess", { params: { path } })),
    ["document", "documents"],
  );
  return (
    <Page>
      <PageHeader
        back={{ href: "/knowledge", label: t("Knowledge") }}
        title={document.title}
        actions={
          <>
            {document.can_edit_text && (
              <Button variant="outline" onClick={() => setDialog("text")}>
                <PencilIcon /> {t("Edit")}
              </Button>
            )}
            <Button variant="outline" onClick={() => void download(document.id)}>
              <DownloadIcon /> {t("Download")}
            </Button>
            {document.can_manage && (
              <Menu>
                <MenuTrigger asChild>
                  <Button variant="outline" size="icon" aria-label={t("More")}>
                    <EllipsisIcon />
                  </Button>
                </MenuTrigger>
                <MenuContent>
                  <MenuItem icon={<LockKeyholeIcon />} onSelect={() => setDialog("readers")}>
                    {t("Title, and who can read it")}
                  </MenuItem>
                  <MenuItem icon={<RotateCwIcon />} onSelect={() => again.mutate(undefined)}>
                    {t("Read the file again")}
                  </MenuItem>
                  <MenuSeparator />
                  <MenuItem icon={<Trash2Icon />} danger onSelect={() => setDialog("delete")}>
                    {t("Delete")}
                  </MenuItem>
                </MenuContent>
              </Menu>
            )}
          </>
        }
      />
      <Dialog open={dialog !== null} onOpenChange={(open) => !open && setDialog(null)}>
        {dialog === "text" && <EditArticle document={document} onDone={() => setDialog(null)} />}
        {dialog === "readers" && <EditReaders document={document} onDone={() => setDialog(null)} />}
        {dialog === "delete" && <Delete document={document} />}
      </Dialog>
      <Facts
        className="grid-cols-2 sm:grid-cols-3"
        items={[
          [t("Kind"), t(DOCUMENT_KIND[document.kind])],
          [
            t("document::About"),
            document.client && (
              <AppLink key="client" href={`/clients/${document.client.id}`}>
                {document.client.name}
              </AppLink>
            ),
          ],
          [t("Who can read it"), readersOf(t, document)],
          [
            t("Added"),
            `${time.ago(document.created_at)}${document.uploaded_by ? `, ${document.uploaded_by.full_name}` : ""}`,
          ],
          [t("File"), `${document.file_name}, ${t.fileSize(document.size_bytes)}`],
        ]}
      />
      {document.status === "failed" ? (
        <Sheet className="border-destructive p-4">
          <DocumentStatus status="failed" />
          <p className="mt-1.5 text-sm">{document.error}</p>
        </Sheet>
      ) : (
        document.status !== "ready" && <DocumentStatus status={document.status} />
      )}
      {document.warning && <p className="text-sm text-muted-foreground">{document.warning}</p>}
      <Passages document={document} />
    </Page>
  );
}

/** The text as the assistant knows it: cut into passages, each of which it can quote on its own. */
function Passages({ document }: { document: DocumentDetail }) {
  const t = useT();
  const wanted = Number(useSearchParams().get("passage") ?? NaN);
  const found = useRef<HTMLLIElement>(null);
  useEffect(() => {
    found.current?.scrollIntoView({ block: "center" });
  }, [wanted]);
  if (document.passages.length === 0)
    return document.status === "ready" ? <Empty title={t("There is no text in this file")} /> : null;
  return (
    <ol className="grid gap-3">
      {document.passages.map((passage) => {
        const isWanted = passage.ordinal === wanted;
        return (
          <li
            key={passage.ordinal}
            ref={isWanted ? found : undefined}
            aria-current={isWanted || undefined}
            className={cn(
              "rounded-lg border bg-card px-4 py-3.5 sm:px-5",
              isWanted && "outline-2 outline-ring",
            )}
          >
            {(passage.page || isWanted) && (
              <p className="mb-1.5 text-xs text-muted-foreground">
                {[
                  isWanted && t("The passage you were looking for"),
                  passage.page && t("Page {page}", { page: passage.page }),
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            )}
            {passage.heading && <h2 className="mb-1.5 text-sm">{passage.heading}</h2>}
            <Markdown>{passage.text}</Markdown>
          </li>
        );
      })}
    </ol>
  );
}

const audienceOf = (document: DocumentDetail): Audience => ({
  kind: document.kind,
  team: document.client ? null : (document.team?.id ?? null),
  client: document.client && { id: document.client.id, name: document.client.name },
  role: document.min_role,
});

const bodyOf = (title: string, audience: Audience) => ({
  title: title.trim(),
  kind: audience.kind,
  team_id: audience.team,
  client_id: audience.client?.id ?? null,
  min_role: audience.role,
});

function EditReaders({ document, onDone }: { document: DocumentDetail; onDone: () => void }) {
  const t = useT();
  const [title, setTitle] = useState(document.title);
  const [audience, setAudience] = useState(audienceOf(document));
  // As it was when this was opened. If a colleague hides the document meanwhile, it must stay hidden.
  const [before] = useState(() => bodyOf(title, audience));
  const now = bodyOf(document.title, audienceOf(document));
  const save = useSaving(
    () =>
      unwrap(
        api.PATCH("/api/v1/knowledge/{document_id}", {
          params: { path: { document_id: document.id } },
          body: changed(before, bodyOf(title, audience)),
        }),
      ),
    ["document", "documents"],
    { meta: { quiet: true }, onSuccess: onDone },
  );
  return (
    <DialogContent title={t("Title, and who can read it")} className="sm:max-w-xl">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (title.trim() && !save.isPending) save.mutate(undefined);
        }}
      >
        <DialogBody className="grid gap-4">
          <Field label={t("Title")}>
            {(control) => (
              <Input
                autoFocus
                maxLength={200}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                {...control}
              />
            )}
          </Field>
          <AudienceFields value={audience} onChange={setAudience} />
          {!save.isPending && isOvertaken(before, now, bodyOf(title, audience)) ? (
            <Overtaken />
          ) : (
            <FormError error={save.error} />
          )}
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={!title.trim() || save.isPending}>
            {t("Save")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}

function Delete({ document }: { document: DocumentDetail }) {
  const t = useT();
  const router = useRouter();
  const remove = useSaving(
    () =>
      unwrap(
        api.DELETE("/api/v1/knowledge/{document_id}", { params: { path: { document_id: document.id } } }),
      ),
    ["documents"],
    { meta: { quiet: true }, onSuccess: () => router.push("/knowledge") },
  );
  return (
    <DialogContent
      title={t("Delete this document?")}
      description={t("“{title}” and its file disappear for good. The assistant will not find it anymore.", {
        title: document.title,
      })}
    >
      <Answers
        yes={t("Delete")}
        onYes={() => remove.mutate(undefined)}
        isBusy={remove.isPending}
        error={remove.error}
      />
    </DialogContent>
  );
}
