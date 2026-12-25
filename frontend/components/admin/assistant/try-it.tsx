"use client";

import { SendHorizontalIcon, SquareIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Answer, Question } from "@/components/chat/messages";
import { turnsOf } from "@/components/chat/turns";
import { useT } from "@/components/language";
import { FormError, Sheet, SheetHeader } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Toggle } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { ApiError, streamEvents } from "@/lib/api-client";
import { messagesAfter, NOTHING_YET, progressAfter, type Progress } from "@/lib/conversation";
import { useDraft } from "@/lib/drafts";
import { cn } from "@/lib/utils";
import type { AgentEvent, Message } from "@/types";

type Test = {
  version: number;
  messages: Message[];
  progress: Progress;
  startedAt: number;
  firstWordAfter: number | null;
  tookMs: number | null;
};

/** Ask a version something before everybody gets it. */
export function TryIt({ prepare }: { prepare: () => Promise<number> }) {
  const t = useT();
  const [message, setMessage] = useDraft("admin/assistant/try");
  const [isSpoken, setSpoken] = useState(false);
  const [test, setTest] = useState<Test | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [controller, setController] = useState<AbortController | null>(null);
  const running = useRef<AbortController | null>(null);
  useEffect(() => () => running.current?.abort(), []);
  const canAsk = message.trim() !== "" && !controller;

  async function ask() {
    if (!canAsk) return;
    const abort = new AbortController();
    running.current = abort;
    setController(abort);
    setError(null);
    try {
      const version = await prepare();
      const startedAt = performance.now();
      setTest({
        version,
        messages: [],
        progress: NOTHING_YET,
        startedAt,
        firstWordAfter: null,
        tookMs: null,
      });
      const events = streamEvents<AgentEvent>("/api/v1/admin/assistant/try", {
        body: { message: message.trim(), version, speaking: isSpoken },
        signal: abort.signal,
      });
      for await (const event of events) {
        if (event.event === "error") throw new ApiError(409, event.data.code, event.data.message);
        setTest(
          (now) =>
            now && {
              ...now,
              messages: messagesAfter(event, now.messages),
              progress: { ...now.progress, ...progressAfter(event, now.progress) },
              firstWordAfter:
                now.firstWordAfter ?? (event.event === "text.delta" ? performance.now() - startedAt : null),
              tookMs: event.event === "run.finished" ? performance.now() - startedAt : now.tookMs,
            },
        );
      }
    } catch (failure) {
      if (!abort.signal.aborted) setError(failure);
    } finally {
      setController(null);
      running.current = null;
      setTest((now) => now && { ...now, progress: NOTHING_YET });
    }
  }

  return (
    <Sheet>
      <SheetHeader
        title={t("Try it")}
        description={t("It really looks things up, but it only pretends to change something.")}
        className="border-b"
      />
      <div className="grid gap-4 p-4">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void ask();
          }}
          className="grid gap-3"
        >
          <Textarea
            aria-label={t("A question to test")}
            placeholder={t("A question that it should answer well")}
            maxLength={4000}
            value={message}
            onChange={(event) => setMessage(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                void ask();
              }
            }}
            className="min-h-16"
          />
          <div className="flex items-center justify-between gap-3">
            <Toggle label={t("As if spoken")} checked={isSpoken} onChange={setSpoken} />
            {controller ? (
              <Button variant="outline" onClick={() => controller.abort()}>
                <SquareIcon className="fill-current" /> {t("button::Stop")}
              </Button>
            ) : (
              <Button type="submit" aria-disabled={!canAsk}>
                <SendHorizontalIcon /> {t("button::Ask")}
              </Button>
            )}
          </div>
        </form>
        <FormError error={error} />
        {test && (
          <div aria-live="polite" aria-busy={controller !== null} className="grid gap-4 border-t pt-4">
            {turnsOf(test.messages).map((turn) => (
              <div key={turn.key} className="grid gap-4">
                {turn.question && <Question message={turn.question} />}
                <Answer turn={turn} progress={test.progress} />
              </div>
            ))}
            {!test.messages.length && test.progress.text && <p>{test.progress.text}</p>}
            <p className={cn("text-xs text-muted-foreground", controller && "lamp-busy")}>
              {[
                test.version === 0
                  ? t("Asked the built-in version")
                  : t("Asked version {number}", { number: test.version }),
                test.firstWordAfter !== null &&
                  t("first word after {time}", { time: t.took(test.firstWordAfter) }),
                test.tookMs !== null && t("finished after {time}", { time: t.took(test.tookMs) }),
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
        )}
      </div>
    </Sheet>
  );
}
