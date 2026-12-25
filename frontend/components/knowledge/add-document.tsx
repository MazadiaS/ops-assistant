"use client";

import { useQueryClient } from "@tanstack/react-query";
import { FileTextIcon, UploadIcon, XIcon } from "lucide-react";
import { useId, useRef, useState } from "react";

import { AudienceFields, type Audience } from "@/components/knowledge/audience-fields";
import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";
import { DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { messageOf, uploadFile } from "@/lib/api-client";
import { notify } from "@/lib/notify";
import type { Speak } from "@/lib/speak";
import { cn } from "@/lib/utils";
import type { Document } from "@/types";

// As in backend/app/services/parsing.py.
const ACCEPT = [".pdf", ".docx", ".txt", ".md", ".markdown", ".csv"];
const MOST_MB = 25;
const FRESH: Audience = { kind: "guide", team: null, client: null, role: "support" };

type Upload = {
  file: File;
  progress: number;
  problem: string | null;
  /** There is no use in sending it. */
  isUnfit: boolean;
  isDone: boolean;
};

/** What the server would say in the end, before anything is sent. */
function flawOf(t: Speak, file: File): string | null {
  if (file.size > MOST_MB * 1024 * 1024)
    return t("Too large. Files can be at most {most} MB.", { most: MOST_MB });
  if (!ACCEPT.some((ending) => file.name.toLowerCase().endsWith(ending)))
    return t("This file type is not supported. Use PDF, Word (.docx), text, Markdown or CSV.");
  return null;
}

/** The content of a dialog. Several files share the kind and the readers. */
export function UploadDocuments({ onDone }: { onDone: () => void }) {
  const t = useT();
  const queries = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const id = useId();
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [audience, setAudience] = useState(FRESH);
  const [isBusy, setBusy] = useState(false);
  const [isOver, setOver] = useState(false);
  const waiting = uploads.filter(({ isDone, isUnfit }) => !isDone && !isUnfit);

  const change = (file: File, how: Partial<Upload>) =>
    setUploads((all) => all.map((one) => (one.file === file ? { ...one, ...how } : one)));

  function add(files: FileList | null) {
    const chosen = [...(files ?? [])].filter(
      (file) => !uploads.some(({ file: known }) => known.name === file.name && known.size === file.size),
    );
    const fresh = chosen.map((file) => {
      const problem = flawOf(t, file);
      return { file, progress: 0, problem, isUnfit: problem !== null, isDone: false };
    });
    setUploads([...uploads, ...fresh]);
  }

  async function send() {
    if (isBusy || !waiting.length) return;
    setBusy(true);
    let sent = 0;
    // One after the other: many large files at once would only slow each other down.
    for (const { file } of waiting) {
      change(file, { problem: null, progress: 0 });
      try {
        await uploadFile<Document>("/api/v1/knowledge", file, {
          fields: {
            kind: audience.kind,
            min_role: audience.role,
            ...(audience.team && { team_id: audience.team }),
            ...(audience.client && { client_id: audience.client.id }),
          },
          onProgress: (progress) => change(file, { progress }),
        });
        change(file, { isDone: true });
        sent++;
      } catch (error) {
        change(file, { problem: messageOf(error) });
      }
    }
    void queries.invalidateQueries({ queryKey: ["documents"] });
    setBusy(false);
    // With one that did not fit, the list stays open: it says which.
    if (sent === uploads.filter(({ isDone }) => !isDone).length) {
      onDone();
      notify.success(
        t(
          "{count} document added. The assistant can use it as soon as it has been read. | {count} documents added. The assistant can use them as soon as they have been read.",
          { count: sent },
        ),
      );
    }
  }

  return (
    <DialogContent
      title={t("Upload documents")}
      onPointerDownOutside={(event) => uploads.length > 0 && event.preventDefault()}
      className="sm:max-w-xl"
    >
      <DialogBody className="grid gap-5">
        <div
          onDragOver={(event) => {
            event.preventDefault();
            setOver(true);
          }}
          onDragLeave={() => setOver(false)}
          onDrop={(event) => {
            event.preventDefault();
            setOver(false);
            add(event.dataTransfer.files);
          }}
          className={cn(
            "grid justify-items-center gap-2 rounded-lg border border-dashed border-input px-4 py-6 text-center text-sm",
            isOver && "border-primary bg-accent",
          )}
        >
          <Button variant="outline" onClick={() => input.current?.click()}>
            <UploadIcon /> {t("Choose files")}
          </Button>
          <p id={id} className="text-muted-foreground">
            {t("Or drop them here. PDF, Word, text, Markdown or CSV, up to {most} MB each.", {
              most: MOST_MB,
            })}
          </p>
          <input
            ref={input}
            type="file"
            multiple
            accept={ACCEPT.join()}
            aria-label={t("Files")}
            aria-describedby={id}
            tabIndex={-1}
            onChange={(event) => {
              add(event.target.files);
              event.target.value = "";
            }}
            className="sr-only"
          />
        </div>
        {uploads.length > 0 && (
          <ul className="grid gap-2">
            {uploads.map((upload) => (
              <Line
                key={upload.file.name + upload.file.size}
                upload={upload}
                isBusy={isBusy}
                onRemove={() => setUploads(uploads.filter((one) => one !== upload))}
              />
            ))}
          </ul>
        )}
        <AudienceFields value={audience} onChange={setAudience} />
      </DialogBody>
      <DialogFooter>
        <DialogClose asChild>
          <Button variant="ghost">{t("Cancel")}</Button>
        </DialogClose>
        <Button aria-disabled={isBusy || !waiting.length} onClick={send}>
          {isBusy
            ? t("Uploading…")
            : waiting.length > 1
              ? t("Upload {count} file | Upload {count} files", { count: waiting.length })
              : t("Upload")}
        </Button>
      </DialogFooter>
    </DialogContent>
  );
}

function Line({ upload, isBusy, onRemove }: { upload: Upload; isBusy: boolean; onRemove: () => void }) {
  const t = useT();
  const { file, progress, problem, isDone } = upload;
  return (
    <li className="grid gap-1 text-sm">
      <div className="flex items-center gap-2.5">
        <FileTextIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
        <span className="min-w-0 flex-1 truncate font-semibold">{file.name}</span>
        <span className="text-xs text-muted-foreground tabular-nums">
          {isDone
            ? t("Uploaded")
            : isBusy && progress > 0
              ? `${Math.round(progress * 100)} %`
              : t.fileSize(file.size)}
        </span>
        {!isDone && !isBusy && (
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={t("Leave out {name}", { name: file.name })}
            onClick={onRemove}
          >
            <XIcon />
          </Button>
        )}
      </div>
      {problem && (
        <p role="alert" className="pl-6.5 text-destructive">
          {problem}
        </p>
      )}
    </li>
  );
}
