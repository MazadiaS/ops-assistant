"use client";

import { ArrowUpIcon, MicIcon, SquareIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useRef } from "react";

import { useT } from "@/components/language";
import { SignalLine } from "@/components/signal-line";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";
import type { Run } from "@/lib/assistant";
import { FIELD, isFocusInUse } from "@/lib/focus";
import { useIsReady } from "@/lib/hooks";
import { endsWord } from "@/lib/keys";
import type { SignalState } from "@/lib/signal";
import { tooLong } from "@/lib/validation";

export function Composer({
  draft,
  onChange,
  onSend,
  onStop,
  run,
  isWaiting,
  voiceHref,
  isDisabled,
}: {
  draft: string;
  onChange: (text: string) => void;
  onSend: (text: string) => void;
  onStop: () => void;
  run: Run | null;
  /** An action needs a decision. */
  isWaiting: boolean;
  voiceHref: string;
  isDisabled?: boolean;
}) {
  const t = useT();
  const id = useId();
  const field = useRef<HTMLTextAreaElement>(null);
  const isReady = useIsReady();
  const isBusy = run !== null && run.state !== "failed";
  const problem = tooLong(t, draft, "message");
  const canSend = draft.trim() !== "" && !problem && !isBusy && !isDisabled && isReady;

  // Somebody who comes here wants to write. On a phone the keyboard would cover half of the page.
  useEffect(() => {
    if (window.matchMedia("(pointer: fine)").matches && !isFocusInUse()) field.current?.focus();
  }, []);

  function send() {
    if (!canSend) return;
    onSend(draft.trim());
    field.current?.focus();
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
      className="grid gap-1"
    >
      <SignalLine state={signalOf(run, isWaiting)} level={writingLevel} />
      <div className="flex items-end gap-1.5 rounded-lg border border-input bg-card p-1.5 focus-within:outline-2 focus-within:outline-ring">
        <textarea
          ref={field}
          id={FIELD.message}
          rows={1}
          dir="auto"
          value={draft}
          aria-label={t("Message to the assistant")}
          aria-invalid={problem ? true : undefined}
          aria-describedby={problem ? `${id}-problem` : undefined}
          placeholder={
            isWaiting ? t("Decide above, or say what should be different") : t("Ask, or say what needs doing")
          }
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.shiftKey || endsWord(event)) return;
            // On a phone, Enter begins a new line: there is a button to send.
            if (!window.matchMedia("(pointer: fine)").matches) return;
            event.preventDefault();
            send();
          }}
          className="field-sizing-content max-h-52 min-h-9 flex-1 resize-none bg-transparent px-2.5 py-1.5 leading-6 outline-none placeholder:text-muted-foreground pointer-coarse:min-h-11 pointer-coarse:py-2.5 pointer-coarse:text-[1rem]"
        />
        <Tooltip text={t("Talk instead")}>
          <Button asChild variant="ghost" size="icon">
            <Link href={voiceHref} aria-label={t("Talk instead of writing")}>
              <MicIcon className="size-4.5" />
            </Link>
          </Button>
        </Tooltip>
        {isBusy ? (
          <Tooltip text={t("button::Stop")}>
            <Button
              size="icon"
              variant="outline"
              aria-label={t("Stop the assistant")}
              aria-disabled={run.state === "stopping"}
              onClick={onStop}
            >
              <SquareIcon className="size-3.5 fill-current" />
            </Button>
          </Tooltip>
        ) : (
          <Button type="submit" size="icon" aria-label={t("Send")} aria-disabled={!canSend}>
            <ArrowUpIcon className="size-4.5" />
          </Button>
        )}
      </div>
      {problem && (
        <p id={`${id}-problem`} role="alert" className="px-1 text-sm text-destructive">
          {problem}
        </p>
      )}
    </form>
  );
}

function signalOf(run: Run | null, isWaiting: boolean): SignalState {
  if (run && run.state !== "failed") return run.text ? "speaking" : "working";
  return isWaiting ? "waiting" : "idle";
}

/** While it writes there is nothing to hear, but the line shows that something arrives. */
function writingLevel(): number {
  const now = performance.now() / 1000;
  return 0.3 + 0.3 * Math.abs(Math.sin(now * 2.6) * Math.sin(now * 1.1 + 1));
}
