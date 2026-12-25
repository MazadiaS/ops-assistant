"use client";

import { KeyboardIcon, MessageSquareTextIcon, MicIcon } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { blocksOf, turnsOf } from "@/components/chat/turns";
import { ModeNotice } from "@/components/chat/welcome";
import { useT } from "@/components/language";
import { AppLink } from "@/components/link-chip";
import { FormError } from "@/components/page";
import { SignalLine } from "@/components/signal-line";
import { Preparing, RunSheet } from "@/components/tool-call-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ModeChoice, ModeHint, STATE_WORDS, VoiceControls } from "@/components/voice-controls";
import { useVoice, useVoiceView } from "@/components/voice/voice-provider";
import { api, unwrap } from "@/lib/api-client";
import { useConversation, useRun } from "@/lib/assistant";
import { FIELD, goOnAt } from "@/lib/focus";
import { useIsReady } from "@/lib/hooks";
import { useChosenMicrophone } from "@/lib/microphones";
import { useStatus } from "@/lib/queries";
import { useKeepInSession, useSession } from "@/lib/session";
import { SIGNAL_OF } from "@/lib/signal";
import { cn } from "@/lib/utils";
import { shownState, type ShownState, type VoiceView } from "@/lib/voice";
import type { ToolCall, VoiceMode } from "@/types";

export const signalOf = (view: VoiceView) => SIGNAL_OF[shownState(view)];

/** The script of the demo mode always understands this, also when a company has written suggestions of its own. */
const SAID_IN_ENGLISH = "What is overdue in my team?";

export function VoiceRoom() {
  const asked = useSearchParams().get("conversation");
  const router = useRouter();
  const voice = useVoice();
  const view = useVoiceView();
  const { me } = useSession();
  const keep = useKeepInSession();
  const [microphone] = useChosenMicrophone();
  const [mode, setMode] = useState<VoiceMode>(me.preferences.voice_mode);
  const isOn = view !== null && view.phase !== "ended";
  const id = isOn ? view.conversationId : asked;

  // A conversation that began here gets its address, so that a reload or the way back leads to it.
  useEffect(() => {
    if (isOn && id && id !== asked) router.replace(`/voice?conversation=${id}`, { scroll: false });
  }, [asked, id, isOn, router]);

  function choose(next: VoiceMode) {
    setMode(next);
    // Only a preference. If it cannot be stored, it still counts for now.
    unwrap(api.PATCH("/api/v1/auth/me", { body: { voice_mode: next } })).then(keep, () => undefined);
  }

  if (isOn) return <Conversation view={view} onHangUp={voice.end} />;
  return (
    <Entrance
      conversationId={asked}
      mode={mode}
      onChoose={choose}
      problem={view?.problem ?? null}
      onStart={() => void voice.start(asked, { mode, hasCues: me.preferences.voice_cues, microphone })}
    />
  );
}

function Entrance({
  conversationId,
  mode,
  onChoose,
  problem,
  onStart,
}: {
  conversationId: string | null;
  mode: VoiceMode;
  onChoose: (mode: VoiceMode) => void;
  problem: { title: string; message: string } | null;
  onStart: () => void;
}) {
  const t = useT();
  const status = useStatus();
  const conversation = useConversation(conversationId);
  const isReady = useIsReady();
  const isPossible = status.data?.state !== "not_configured";
  const title = conversation.data?.title;
  return (
    <div className="mx-auto grid min-h-full w-full max-w-2xl content-center gap-7 px-4 py-10 sm:px-6">
      <SignalLine state="idle" className="h-10" />
      {problem ? (
        <div role="alert" className="grid gap-1.5">
          <h1 className="text-2xl">{problem.title}</h1>
          <p className="max-w-lg text-muted-foreground">{problem.message}</p>
        </div>
      ) : (
        <div className="grid gap-1.5">
          <h1 className="text-2xl sm:text-[2.125rem]">
            {conversationId ? t("Continue by voice") : t("Talk with the assistant")}
          </h1>
          <p className="max-w-lg text-muted-foreground">
            {title && (
              <>
                <strong className="text-foreground">{title}</strong>.{" "}
              </>
            )}
            {t("It answers aloud, and asks you before it changes anything.")}
          </p>
        </div>
      )}
      {status.data && (
        <ModeNotice state={status.data.state} example={status.data.voice.suggestions[0] ?? SAID_IN_ENGLISH} />
      )}
      {status.data?.voice.only_english && t.language !== "en" && (
        <p className="rounded-md border border-dashed border-input px-3.5 py-2.5 text-sm text-muted-foreground">
          {t.rich(
            "<strong>By voice, the assistant only knows English.</strong> In the chat you can write in your own language.",
            { strong: (words) => <strong className="text-foreground">{words}</strong> },
          )}
        </p>
      )}
      <div className="grid gap-2">
        <ModeChoice value={mode} onChange={onChoose} />
        <ModeHint mode={mode} />
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          size="lg"
          autoFocus
          onClick={onStart}
          aria-disabled={!isReady || !isPossible}
          className="h-14 rounded-xl px-7 text-lg"
        >
          <MicIcon className="size-5" /> {problem ? t("Start again") : t("Start talking")}
        </Button>
        {(conversationId || problem) && (
          <Button asChild variant={problem ? "outline" : "ghost"} size="lg">
            <Link href={conversationId ? `/chat/${conversationId}` : "/chat"}>
              <MessageSquareTextIcon /> {problem ? t("Write instead") : t("Open as chat")}
            </Link>
          </Button>
        )}
      </div>
      {status.data && <WhereSpeechGoes voice={status.data.voice} />}
    </div>
  );
}

const MOST_LINKS = 6;

/** What the answer is about, one tap away: nobody can click on something that is only said. */
function Mentioned({ calls }: { calls: ToolCall[] }) {
  const t = useT();
  const links = new Map(calls.flatMap((call) => call.links.map(({ href, label }) => [href, label])));
  if (!links.size) return null;
  return (
    <ul aria-label={t("What this is about")} className="flex flex-wrap gap-2">
      {[...links].slice(0, MOST_LINKS).map(([href, label]) => (
        <li key={href} className="min-w-0">
          <AppLink
            href={href}
            className="block truncate rounded-md border bg-card px-3 py-1.5 text-sm pointer-coarse:py-3"
          >
            {label}
          </AppLink>
        </li>
      ))}
    </ul>
  );
}

/** Whoever speaks into a microphone should know who hears it. */
function WhereSpeechGoes({ voice }: { voice: { stt: string; tts: string } }) {
  const t = useT();
  return (
    <p className="max-w-lg text-xs text-muted-foreground">
      {voice.stt === "browser"
        ? t(
            "Once you start, your browser recognizes what you say. Chrome and Edge use a service of their makers for that.",
          )
        : voice.stt === "openai"
          ? t("Once you start, your recordings go to OpenAI, which turns them into text.")
          : t("Once you start, a speech service of your company turns what you say into text.")}{" "}
      {t("Only the text is kept, not the sound. The voice you hear is generated by a computer.")}
    </p>
  );
}

function Conversation({ view, onHangUp }: { view: VoiceView; onHangUp: () => void }) {
  const t = useT();
  const voice = useVoice();
  const conversation = useConversation(view.conversationId);
  const run = useRun(view.conversationId);
  const [isTyping, setTyping] = useState(false);
  const state = shownState(view);
  const calls = blocksOf(turnsOf(conversation.data?.messages ?? []).at(-1)?.steps ?? []).flatMap((block) =>
    block.type === "calls" ? block.calls : [],
  );
  // What was asked just now has no actions yet, and those of the last question must not stand below it.
  const isAnswered = run !== null || state !== "transcribing";
  const problem = run?.state === "failed" ? run.error : null;
  const needsDecision = calls.some((call) => call.status === "pending_approval");

  return (
    <div className="flex h-full min-h-0 flex-col">
      <header className="flex h-13 shrink-0 items-center gap-2 border-b px-4 sm:px-6">
        <h1 className="min-w-0 flex-1 truncate text-base">
          {conversation.data?.title ?? t("New conversation")}
        </h1>
        {view.conversationId && (
          <Button asChild variant="ghost" size="sm">
            <Link href={`/chat/${view.conversationId}`}>
              <MessageSquareTextIcon /> <span className="max-sm:sr-only">{t("Show as chat")}</span>
            </Link>
          </Button>
        )}
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto grid w-full max-w-3xl grid-cols-[minmax(0,1fr)] gap-5 px-4 py-5 sm:px-6">
          <div className="grid gap-1.5">
            <SignalLine state={signalOf(view)} level={voice.level} className="h-20 sm:h-24" />
            <div className="grid grid-cols-[1fr_auto_1fr] items-baseline gap-4 text-sm">
              <span className="text-muted-foreground">{t("person::You")}</span>
              <StateWords state={state} isPaused={view.phase === "reconnecting"} />
              <span className="text-right text-muted-foreground">{t("Assistant")}</span>
            </div>
          </div>

          <Captions view={view} />

          {isAnswered && (calls.length > 0 || run?.preparing) && (
            <RunSheet
              // What needs a decision must not hide below the edge.
              ref={
                needsDecision
                  ? (sheet) => sheet?.scrollIntoView({ block: "nearest", behavior: "smooth" })
                  : undefined
              }
              calls={calls}
              onDecide={(call, approved) => {
                voice.decide(call.id, approved);
                goOnAt(FIELD.microphone);
              }}
              hint={t("Or just say yes or no.")}
            >
              {run?.preparing && <Preparing title={run.preparing} />}
            </RunSheet>
          )}
          {isAnswered && <Mentioned calls={calls} />}
          <FormError error={problem} />
          {!problem && view.notice && (
            <p role="status" className="text-sm text-muted-foreground">
              {view.notice}
            </p>
          )}
          {view.ears === "none" && (
            <p className="text-sm text-muted-foreground">
              {t(
                "This browser cannot recognize speech, and no speech service is connected. You can write, and listen to the answers. Chrome, Edge and Safari can do both.",
              )}
            </p>
          )}
        </div>
      </div>

      <div className="mx-auto grid w-full max-w-3xl grid-cols-[minmax(0,1fr)] gap-3 px-4 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))] sm:px-6">
        {(isTyping || view.ears === "none") && <Typed onSend={(text) => voice.write(text)} />}
        <VoiceControls view={view} onHangUp={onHangUp} />
        {view.ears !== "none" && (
          <Button
            variant="link"
            size="sm"
            aria-expanded={isTyping}
            onClick={() => setTyping(!isTyping)}
            className="justify-self-center text-muted-foreground"
          >
            <KeyboardIcon /> {isTyping ? t("Hide the field") : t("Type something, such as a name")}
          </Button>
        )}
      </div>
    </div>
  );
}

function StateWords({ state, isPaused }: { state: ShownState; isPaused: boolean }) {
  const t = useT();
  const isLive = state === "listening" || state === "hearing";
  return (
    <span
      className={cn(
        "text-center font-bold",
        isLive && "text-live-ink",
        state === "awaiting_approval" && "text-wait-ink",
      )}
    >
      {isPaused ? t("Connecting again…") : t(STATE_WORDS[state])}
    </span>
  );
}

/** What was said, large enough to be read from the other side of the desk. */
function Captions({ view }: { view: VoiceView }) {
  const t = useT();
  const current = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    current.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [view.reading]);

  if (!view.question && view.lines.length === 0) return <Hints view={view} />;
  return (
    <div className="grid gap-4">
      {view.question && (
        <p dir="auto" className={cn("text-lg text-muted-foreground wrap-anywhere", view.isGuess && "italic")}>
          <span className="sr-only">{t("You said:")} </span>
          {view.question}
        </p>
      )}
      {view.lines.length > 0 && (
        <p dir="auto" className="text-[1.375rem] leading-snug font-semibold wrap-anywhere sm:text-[1.625rem]">
          <span className="sr-only">{t("The assistant says:")} </span>
          {view.lines.map((line) => {
            const isCurrent = line.sentence === view.reading;
            return (
              <span
                key={line.sentence}
                ref={isCurrent ? current : undefined}
                className={cn(
                  "transition-colors duration-200",
                  view.reading !== null && !isCurrent && "text-muted-foreground",
                )}
              >
                {line.text}{" "}
              </span>
            );
          })}
        </p>
      )}
    </div>
  );
}

function Hints({ view }: { view: VoiceView }) {
  const t = useT();
  const status = useStatus();
  if (view.phase !== "live") return null;
  const examples = (status.data?.voice.suggestions ?? []).filter((one) => !one.endsWith("…")).slice(0, 2);
  return (
    <div className="grid justify-items-center gap-1.5 py-4 text-center text-muted-foreground">
      {examples.map((example): ReactNode => (
        <p key={example} className="text-lg">
          {t("“{text}”", { text: example })}
        </p>
      ))}
    </div>
  );
}

function Typed({ onSend }: { onSend: (text: string) => void }) {
  const t = useT();
  const [text, setText] = useState("");
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (!text.trim()) return;
        onSend(text.trim());
        setText("");
      }}
      className="flex gap-2"
    >
      <Input
        autoFocus
        value={text}
        maxLength={4000}
        aria-label={t("Write to the assistant")}
        placeholder={t("A name or a number")}
        onChange={(event) => setText(event.target.value)}
      />
      <Button type="submit" variant="outline" aria-disabled={!text.trim()}>
        {t("Send")}
      </Button>
    </form>
  );
}
