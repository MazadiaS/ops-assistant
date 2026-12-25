"use client";

import { PhoneOffIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useT } from "@/components/language";
import { SignalLine } from "@/components/signal-line";
import { Button } from "@/components/ui/button";
import { MicKey, STATE_WORDS } from "@/components/voice-controls";
import { useVoice, useVoiceView } from "@/components/voice/voice-provider";
import { signalOf } from "@/components/voice/voice-room";
import { shownState } from "@/lib/voice";

/** A conversation goes on while the person looks at another page. An open microphone must never be a surprise. */
export function VoiceBar() {
  const t = useT();
  const voice = useVoice();
  const view = useVoiceView();
  const isElsewhere = usePathname() !== "/voice";
  if (!view || !isElsewhere) return null;
  // The microphone was blocked, for example. Then there is nothing to go back to.
  if (view.phase === "ended" && !view.conversationId) return null;
  const href = view.conversationId ? `/voice?conversation=${view.conversationId}` : "/voice";

  return (
    <section
      aria-label={t("Voice conversation")}
      className="flex shrink-0 items-center gap-3 border-b bg-card px-3 py-1.5 sm:px-6"
    >
      {view.phase === "ended" ? (
        <>
          <p role="alert" className="min-w-0 flex-1 truncate text-sm">
            <strong>{view.problem?.title}.</strong> {view.problem?.message}
          </p>
          <Button asChild variant="outline" size="sm">
            <Link href={href}>{t("Talk again")}</Link>
          </Button>
          <Button variant="ghost" size="sm" onClick={voice.end}>
            {t("Close")}
          </Button>
        </>
      ) : (
        <>
          <MicKey view={view} />
          <span className="min-w-28 shrink-0 text-sm font-semibold">{t(STATE_WORDS[shownState(view)])}</span>
          <SignalLine state={signalOf(view)} level={voice.level} className="h-8 min-w-0 flex-1" />
          <Button asChild variant="outline" size="sm" className="max-sm:hidden">
            <Link href={href}>{t("Back to the conversation")}</Link>
          </Button>
          <Button asChild variant="outline" size="sm" className="sm:hidden">
            <Link href={href}>{t("Back")}</Link>
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t("Hang up")}
            onClick={voice.end}
            className="text-destructive"
          >
            <PhoneOffIcon />
          </Button>
        </>
      )}
    </section>
  );
}
