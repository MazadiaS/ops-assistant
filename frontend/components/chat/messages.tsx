"use client";

import { CheckIcon, CopyIcon, MicIcon, ThumbsDownIcon, ThumbsUpIcon } from "lucide-react";
import { useState, type ReactNode } from "react";

import { blocksOf, textOf, type Turn } from "@/components/chat/turns";
import { useT } from "@/components/language";
import { Markdown } from "@/components/markdown";
import { Preparing, RunSheet } from "@/components/tool-call-card";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import type { Progress } from "@/lib/conversation";
import { notify } from "@/lib/notify";
import { useRate } from "@/lib/queries";
import type { Plain } from "@/lib/speak";
import { useTime } from "@/lib/time";
import { tidyEnd } from "@/lib/unfinished";
import { cn } from "@/lib/utils";
import type { Message, ToolCall } from "@/types";

/** What the person has said or written. */
export function Question({ message, isSending }: { message: Message; isSending?: boolean }) {
  const t = useT();
  const time = useTime();
  const isSpoken = message.via === "voice";
  return (
    <div className="flex justify-end">
      <div
        title={time.full(message.created_at)}
        className={cn(
          "max-w-[88%] rounded-lg rounded-br-xs bg-secondary px-3.5 py-2 transition-opacity",
          isSending && "opacity-70",
        )}
      >
        {isSpoken && (
          <span className="mb-0.5 flex items-center gap-1 text-xs text-muted-foreground">
            <MicIcon aria-hidden className="size-3" /> {t("message::Said")}
          </span>
        )}
        <p dir="auto" className="whitespace-pre-wrap wrap-anywhere">
          {textOf(message)}
        </p>
      </div>
    </div>
  );
}

const ENDINGS: Record<string, Plain> = {
  interrupted: "You stopped the answer here.",
  max_tokens: "The answer was cut off because it became too long.",
};

/** Everything the assistant did and said about one question. */
export function Answer({
  turn,
  progress,
  onDecide,
  footer,
}: {
  turn: Turn;
  /** Only while it is still at work on this answer. */
  progress?: Progress;
  onDecide?: (call: ToolCall, approved: boolean) => void;
  footer?: ReactNode;
}) {
  const t = useT();
  const blocks = blocksOf(turn.steps);
  const preparing = progress?.preparing && <Preparing title={progress.preparing} />;
  const last = blocks.at(-1);
  const ending = ENDINGS[turn.steps.at(-1)?.stop_reason ?? ""];
  return (
    <div className="grid gap-3">
      {blocks.map((block) =>
        block.type === "calls" ? (
          <RunSheet key={block.key} calls={block.calls} onDecide={onDecide}>
            {block === last && !progress?.text && preparing}
          </RunSheet>
        ) : block.type === "note" ? (
          <p key={block.key} className="text-sm text-muted-foreground">
            {block.text}
          </p>
        ) : (
          <Markdown key={block.key}>{block.text}</Markdown>
        ),
      )}
      {progress?.note && <p className="text-sm text-muted-foreground">{progress.note}</p>}
      {progress?.text && <Markdown>{tidyEnd(progress.text)}</Markdown>}
      {preparing && (last?.type !== "calls" || progress?.text) && <ol>{preparing}</ol>}
      {ending && <p className="text-sm text-muted-foreground">{t(ending)}</p>}
      {footer}
    </div>
  );
}

/** Below a finished answer. */
export function AnswerTools({ conversationId, message }: { conversationId: string; message: Message }) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  const rate = useRate(conversationId);
  const text = textOf(message);
  const isStored = !message.id.startsWith("local-");
  if (!text || !isStored) return null;

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      notify.error(t("Your browser did not allow copying."));
    }
  }

  return (
    <div className="-ml-2 flex items-center text-muted-foreground">
      <Tooltip text={copied ? t("Copied") : t("Copy")}>
        <Button variant="ghost" size="icon-sm" aria-label={t("Copy the answer")} onClick={copy}>
          {copied ? <CheckIcon /> : <CopyIcon />}
        </Button>
      </Tooltip>
      <Tooltip text={t("This helped")}>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t("This helped")}
          aria-pressed={message.rating === 1}
          onClick={() => rate.mutate({ messageId: message.id, rating: message.rating === 1 ? null : 1 })}
          className="aria-pressed:text-primary aria-pressed:[&_svg]:fill-current"
        >
          <ThumbsUpIcon />
        </Button>
      </Tooltip>
      <Complaint
        isGiven={message.rating === -1}
        onTakeBack={() => rate.mutate({ messageId: message.id, rating: null })}
        onSend={(note) =>
          rate.mutate(
            { messageId: message.id, rating: -1, note },
            { onSuccess: () => notify.success(t("Thank you. Your administrators can see this.")) },
          )
        }
      />
    </div>
  );
}

function Complaint({
  isGiven,
  onSend,
  onTakeBack,
}: {
  isGiven: boolean;
  onSend: (note: string) => void;
  onTakeBack: () => void;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={t("This did not help")}
          title={t("This did not help")}
          aria-pressed={isGiven}
          onClick={(event) => {
            if (!isGiven) return;
            event.preventDefault();
            onTakeBack();
          }}
          className="aria-pressed:text-destructive aria-pressed:[&_svg]:fill-current"
        >
          <ThumbsDownIcon />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80">
        <form
          className="grid gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            onSend(note.trim());
            setOpen(false);
            setNote("");
          }}
        >
          <label className="grid gap-1.5">
            <span className="font-semibold">{t("What was wrong?")}</span>
            <Textarea
              value={note}
              maxLength={1000}
              placeholder={t("Optional")}
              onChange={(event) => setNote(event.target.value)}
              className="min-h-16"
            />
          </label>
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs text-muted-foreground">
              {t("Your administrators will see it with the conversation.")}
            </p>
            <Button type="submit" size="sm">
              {t("Send")}
            </Button>
          </div>
        </form>
      </PopoverContent>
    </Popover>
  );
}
