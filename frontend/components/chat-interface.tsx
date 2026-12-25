"use client";

import { ArrowDownIcon, MicIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";

import { Composer } from "@/components/chat/composer";
import { AnswerTools, Answer, Question } from "@/components/chat/messages";
import { turnsOf } from "@/components/chat/turns";
import { Welcome } from "@/components/chat/welcome";
import { ConversationMenu } from "@/components/conversation-list";
import { Lamp } from "@/components/lamp";
import { useT } from "@/components/language";
import { FormError, Loading, Problem } from "@/components/page";
import { cardOf } from "@/components/tool-call-card";
import { Button } from "@/components/ui/button";
import { announce } from "@/lib/announce";
import {
  placeOf,
  useAssistantRuns,
  useConversation,
  useCreatedConversation,
  useMessageDraft,
  useWork,
  type Run,
} from "@/lib/assistant";
import { isUnanswered, localMessage, openCalls } from "@/lib/conversation";
import { FIELD, focusSoon, goOnAt } from "@/lib/focus";
import { useNow } from "@/lib/hooks";
import { hasFailed, useStatus } from "@/lib/queries";
import { useStickToEnd } from "@/lib/scroll";
import { useTitle } from "@/lib/title";
import type { ConversationDetail, ToolCall } from "@/types";

/** One conversation, or the beginning of a new one. It stays the same component when the first message creates it. */
export function ChatInterface() {
  const t = useT();
  const id = usePathname().split("/")[2] ?? null;
  const runs = useAssistantRuns();
  const created = useCreatedConversation();
  const conversation = useConversation(id);
  const run = useWork(conversation.data, id);
  const status = useStatus();
  const [draft, setDraft] = useMessageDraft(id);
  const waiting = openCalls(conversation.data);
  const isWorking = run !== null && run.state !== "failed";

  useEffect(() => {
    if (id !== null || !created) return;
    // Not a navigation: the page stays as it is, only its address becomes that of the new conversation.
    window.history.replaceState(null, "", `/chat/${created}`);
    runs.forgetCreated();
  }, [created, id, runs]);

  const firstWaiting = waiting[0]?.label;
  useEffect(() => {
    if (firstWaiting && !isWorking)
      announce(t("The assistant needs your OK: {action}", { action: firstWaiting }));
  }, [t, firstWaiting, isWorking]);

  // Whoever answers a card, or stops the assistant, presses something that is gone a moment later.
  const nextCard = isWorking ? undefined : waiting[0];
  const goOnId = nextCard ? cardOf(nextCard) : canType() ? FIELD.message : null;
  useEffect(() => {
    if (!isWorking && goOnId) goOnAt(goOnId);
  }, [isWorking, goOnId]);

  useTitle(conversation.data?.title);
  // It was deleted, or it belongs to somebody else. Nobody should write into it.
  const isMissing = id !== null && hasFailed(conversation);
  const isNew = id === null && !run;
  const { end, scroller, isAway, goToEnd } = useStickToEnd([conversation.data, run]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      {conversation.data && <Header conversation={conversation.data} />}
      <div ref={scroller} className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain">
        <div className="mx-auto w-full max-w-3xl px-4 pt-6 pb-4 sm:px-6">
          {isNew ? (
            <Welcome
              status={status.data}
              onAsk={(question) => runs.send(null, question)}
              onBegin={(beginning) => {
                setDraft(beginning);
                focusSoon(FIELD.message);
              }}
            />
          ) : isMissing ? (
            <Problem error={conversation.error} retry={() => void conversation.refetch()} />
          ) : !conversation.data && id !== null ? (
            <Loading rows={6} />
          ) : (
            <Messages
              conversation={conversation.data}
              run={run}
              onDecide={
                isWorking
                  ? undefined
                  : (call, approved) => {
                      if (id) runs.decide(id, call, approved);
                      if (canType()) goOnAt(FIELD.message);
                    }
              }
              onRetry={() => id && runs.retry(id)}
              onDismiss={() => runs.dismiss(placeOf(id))}
            />
          )}
          <div ref={end} />
        </div>
      </div>
      <div className="relative mx-auto w-full max-w-3xl px-4 pb-[max(1rem,env(safe-area-inset-bottom))] sm:px-6">
        {isAway && !isNew && (
          <Button
            variant="outline"
            size="icon"
            aria-label={t("Go to the newest message")}
            onClick={() => goToEnd("smooth")}
            className="absolute -top-11 left-1/2 -translate-x-1/2 rounded-full shadow-raised"
          >
            <ArrowDownIcon />
          </Button>
        )}
        {isMissing ? (
          <Button asChild variant="outline">
            <Link href="/chat">{t("Begin a new conversation")}</Link>
          </Button>
        ) : (
          <Composer
            key={id ?? "new"}
            draft={draft}
            onChange={setDraft}
            onSend={(text) => {
              setDraft("");
              runs.send(id, text);
              goToEnd();
            }}
            onStop={() => runs.stop(id)}
            run={run}
            isWaiting={waiting.length > 0}
            voiceHref={id ? `/voice?conversation=${id}` : "/voice"}
            isDisabled={status.data?.state === "not_configured"}
          />
        )}
      </div>
    </div>
  );
}

/** On a phone a field that gets the focus brings the keyboard, which covers half of the page. */
const canType = () => typeof window !== "undefined" && window.matchMedia("(pointer: fine)").matches;

function Header({ conversation }: { conversation: ConversationDetail }) {
  const t = useT();
  return (
    <header className="flex h-13 shrink-0 items-center gap-2 border-b px-4 sm:px-6">
      {conversation.channel === "voice" && (
        <MicIcon
          role="img"
          aria-label={t("Began by voice")}
          className="size-4 shrink-0 text-muted-foreground"
        />
      )}
      <h1 className="min-w-0 flex-1 truncate text-base">{conversation.title}</h1>
      <Button asChild variant="ghost" size="sm" className="max-sm:hidden">
        <Link href={`/voice?conversation=${conversation.id}`}>
          <MicIcon /> {t("Continue by voice")}
        </Link>
      </Button>
      <ConversationMenu conversation={conversation} />
    </header>
  );
}

function Messages({
  conversation,
  run,
  onDecide,
  onRetry,
  onDismiss,
}: {
  conversation: ConversationDetail | undefined;
  run: Run | null;
  onDecide?: (call: ToolCall, approved: boolean) => void;
  onRetry: () => void;
  onDismiss: () => void;
}) {
  const t = useT();
  const turns = turnsOf(conversation?.messages ?? []);
  const isWorking = run !== null && run.state !== "failed";
  // The server does not have this one yet.
  if (run?.sending)
    turns.push({ key: "sending", question: localMessage("user", run.sending, "chat"), steps: [] });
  return (
    <div className="grid gap-7">
      {turns.map((turn, index) => {
        const isLast = index === turns.length - 1;
        const answer = turn.steps.at(-1);
        const isAtWork = isLast && isWorking;
        return (
          <article key={turn.key} className="grid gap-4">
            {turn.question && <Question message={turn.question} isSending={turn.key === "sending"} />}
            <Answer
              turn={turn}
              progress={isAtWork ? run : undefined}
              onDecide={isLast ? onDecide : undefined}
              footer={
                isAtWork ? (
                  <AtWork run={run} hasContent={turn.steps.length > 0} />
                ) : (
                  answer && conversation && <AnswerTools conversationId={conversation.id} message={answer} />
                )
              }
            />
          </article>
        );
      })}
      {!run && conversation && isUnanswered(conversation) && (
        <div className="flex flex-wrap items-center gap-3 text-sm text-muted-foreground">
          {t("The assistant did not finish this.")}
          <Button variant="outline" size="sm" onClick={onRetry}>
            {t("Try again")}
          </Button>
        </div>
      )}
      {run?.state === "failed" && (
        <div className="grid justify-items-start gap-3">
          <FormError error={run.error} className="w-full" />
          <div className="flex gap-2">
            {/* What never reached the server cannot be repeated there. It is in the field again, or on its card. */}
            {conversation && isUnanswered(conversation) && (
              <Button variant="outline" size="sm" onClick={onRetry}>
                {t("Try again")}
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={onDismiss}>
              {t("Close")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

/** Before the first word, and between two steps. */
function AtWork({ run, hasContent }: { run: Run; hasContent: boolean }) {
  const t = useT();
  if (run.text || run.preparing) return <span className="sr-only">{t("The assistant is writing.")}</span>;
  return (
    <Waiting
      words={run.state === "stopping" ? t("Stopping…") : hasContent ? t("Working on it…") : t("Thinking…")}
    />
  );
}

function Waiting({ words }: { words: string }) {
  const t = useT();
  const [since] = useState(() => Date.now());
  const time = useNow(1_000) - since;
  return (
    <p role="status" className="flex items-center gap-2.5 text-sm text-muted-foreground">
      <Lamp state="busy" />
      {words}
      {/* A model on one's own computer may need minutes. The seconds say that something is still going on,
          and are not for reading aloud. */}
      {time >= 10_000 && (
        <span aria-hidden className="tabular-nums">
          {t.took(time)}
        </span>
      )}
    </p>
  );
}
