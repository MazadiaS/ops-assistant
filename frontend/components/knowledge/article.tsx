"use client";

import { useState } from "react";

import { AudienceFields, type Audience } from "@/components/knowledge/audience-fields";
import { useT } from "@/components/language";
import { FormError, FromBefore, Loading, Overtaken, Problem } from "@/components/page";
import { Button } from "@/components/ui/button";
import { DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { api, unwrap } from "@/lib/api-client";
import { useDraftOf } from "@/lib/drafts";
import { notify } from "@/lib/notify";
import { hasFailed, useArticle, useSaving } from "@/lib/queries";
import { LONGEST, tooLong } from "@/lib/validation";
import type { Article, Document } from "@/types";

type Text = { title: string; text: string };

const EMPTY: Text & { audience: Audience } = {
  title: "",
  text: "",
  audience: { kind: "runbook", team: null, client: null, role: "support" },
};

const isComplete = ({ title, text }: Text) =>
  title.trim() !== "" && text.trim() !== "" && text.trim().length <= LONGEST.article;

function TextFields({
  value,
  isSaving,
  onChange,
}: {
  value: Text;
  isSaving: boolean;
  onChange: (change: Partial<Text>) => void;
}) {
  const t = useT();
  return (
    <>
      <Field label={t("Title")}>
        {(control) => (
          <Input
            autoFocus
            maxLength={LONGEST.title}
            placeholder={t("How to reset a scanner")}
            value={value.title}
            readOnly={isSaving}
            onChange={(event) => onChange({ title: event.target.value })}
            {...control}
          />
        )}
      </Field>
      <Field
        label={t("Text")}
        error={tooLong(t, value.text, "article")}
        hint={t("Markdown works. Headings help the assistant to find the right passage, and to name it.")}
      >
        {(control) => (
          <Textarea
            placeholder={t("## When to use this\n\n## Steps\n1. ")}
            value={value.text}
            readOnly={isSaving}
            onChange={(event) => onChange({ text: event.target.value })}
            className="min-h-64 font-mono text-[0.8rem]"
            {...control}
          />
        )}
      </Field>
    </>
  );
}

/**
 * Closing the dialog keeps what somebody has written, "Cancel" throws it away. So a wrong key costs
 * nothing, and neither does a session that ends meanwhile.
 */
function Buttons({
  canSave,
  isSaving,
  label,
  onCancel,
}: {
  canSave: boolean;
  isSaving: boolean;
  label: string;
  onCancel: () => void;
}) {
  const t = useT();
  return (
    <DialogFooter>
      <DialogClose asChild>
        <Button variant="ghost" onClick={onCancel}>
          {t("Cancel")}
        </Button>
      </DialogClose>
      <Button type="submit" aria-disabled={!canSave}>
        {isSaving ? t("Saving…") : label}
      </Button>
    </DialogFooter>
  );
}

const FORM = "flex min-h-0 flex-1 flex-col";
const BODY = "grid content-start gap-4";

/** The content of a dialog: a runbook that nobody has written down yet. */
export function WriteArticle({ onDone }: { onDone: () => void }) {
  const t = useT();
  // With who may read it. A text that was meant for managers must not come back for everybody.
  const [draft = EMPTY, setDraft] = useDraftOf<typeof EMPTY>("knowledge/new");
  const { audience } = draft;
  const forget = () => setDraft(undefined);
  const save = useSaving(
    () =>
      unwrap(
        api.POST("/api/v1/knowledge/articles", {
          body: {
            title: draft.title.trim(),
            text: draft.text.trim(),
            kind: audience.kind,
            min_role: audience.role,
            team_id: audience.team,
            client_id: audience.client?.id ?? null,
          },
        }),
      ),
    ["documents"],
    {
      meta: { quiet: true },
      onSuccess: () => {
        forget();
        onDone();
        notify.success(t("Saved. The assistant can use it in a moment."));
      },
    },
  );
  const canSave = isComplete(draft) && !save.isPending;
  return (
    <DialogContent
      title={t("Write an article")}
      placement="side"
      onPointerDownOutside={(event) => (draft.title || draft.text) && event.preventDefault()}
    >
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (canSave) save.mutate(undefined);
        }}
        className={FORM}
      >
        <DialogBody className={BODY}>
          <TextFields
            value={draft}
            isSaving={save.isPending}
            onChange={(change) => setDraft({ ...draft, ...change })}
          />
          <AudienceFields value={audience} onChange={(audience) => setDraft({ ...draft, audience })} />
          <FormError error={save.error} />
        </DialogBody>
        <Buttons canSave={canSave} isSaving={save.isPending} label={t("Save article")} onCancel={forget} />
      </form>
    </DialogContent>
  );
}

/** The content of a dialog, for something that was written here, or uploaded as a text. */
export function EditArticle({ document, onDone }: { document: Document; onDone: () => void }) {
  const t = useT();
  const article = useArticle(document.id);
  return (
    <DialogContent
      title={t("Edit the text")}
      placement="side"
      onPointerDownOutside={(event) => event.preventDefault()}
    >
      {hasFailed(article) ? (
        <Problem error={article.error} retry={() => void article.refetch()} />
      ) : !article.data ? (
        <Loading rows={8} />
      ) : (
        <ArticleForm id={document.id} article={article.data} onDone={onDone} />
      )}
    </DialogContent>
  );
}

function ArticleForm({ id, article, onDone }: { id: string; article: Article; onDone: () => void }) {
  const t = useT();
  // With the state of the text that it began with.
  const [draft, setDraft] = useDraftOf<Article>(`knowledge/${id}/text`);
  const [isFromBefore] = useState(draft !== undefined);
  const value = draft ?? article;
  const forget = () => setDraft(undefined);
  const save = useSaving(
    () =>
      unwrap(
        api.PUT("/api/v1/knowledge/{document_id}/text", {
          params: { path: { document_id: id } },
          // What is there now, and not what it was when they began: the form has told them about that.
          body: { title: value.title.trim(), text: value.text.trim(), basis: article.basis },
        }),
      ),
    ["document", "documents", "article"],
    {
      meta: { quiet: true },
      onSuccess: () => {
        forget();
        onDone();
        notify.success(t("Saved. The assistant can use the new text in a moment."));
      },
    },
  );
  const isOvertaken = value.basis !== article.basis && !save.isPending;
  const canSave = draft !== undefined && isComplete(value) && !save.isPending;
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (canSave) save.mutate(undefined);
      }}
      className={FORM}
    >
      <DialogBody className={BODY}>
        {isFromBefore && draft && <FromBefore />}
        <TextFields
          value={value}
          isSaving={save.isPending}
          onChange={(change) => setDraft({ ...value, ...change })}
        />
        {isOvertaken ? <Overtaken /> : <FormError error={save.error} />}
      </DialogBody>
      <Buttons canSave={canSave} isSaving={save.isPending} label={t("Save")} onCancel={forget} />
    </form>
  );
}
