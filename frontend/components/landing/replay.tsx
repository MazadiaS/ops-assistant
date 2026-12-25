"use client";

import { PlayIcon, SquareIcon } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState } from "react";

import { PROPOSAL, Proposal } from "@/components/approval-card";
import { Lamp } from "@/components/lamp";
import { SignalLine } from "@/components/signal-line";
import { Button } from "@/components/ui/button";
import { goOnAt } from "@/lib/focus";
import { LENGTH, loudnessAt, sceneAt, WAITING, type Part, type Scene } from "@/lib/landing/recording";
import type { Texts } from "@/lib/landing/texts";
import { SIGNAL_OF } from "@/lib/signal";
import { cn } from "@/lib/utils";

/**
 * The recorded conversation. It begins at the moment that matters: the assistant has asked, and waits.
 * The visitor decides, or listens to all of it from the beginning.
 */
export function Replay({ words, className }: { words: Texts["replay"]; className?: string }) {
  const { part, scene, isAudible, level, listen, stop, decide, startOver } = useRecording();
  const titleId = useId();
  const again = useId();
  const { card, said, states } = words;

  return (
    <section aria-label={words.label} className={cn("grid gap-7", className)}>
      <div className="grid gap-2">
        <SignalLine state={SIGNAL_OF[scene.state]} level={level} className="h-24 lg:h-28" />
        <div className="grid grid-cols-[1fr_auto_1fr] items-baseline gap-4 text-sm lg:text-base">
          <span className="text-muted-foreground">{words.you}</span>
          <span
            className={cn(
              "text-center font-bold",
              scene.state === "hearing" && "text-live-ink",
              scene.state === "awaiting_approval" && "text-wait-ink",
            )}
          >
            {states[scene.state as keyof typeof states]}
          </span>
          <span className="text-right text-muted-foreground">{words.assistant}</span>
        </div>
      </div>

      <div className="grid gap-x-10 gap-y-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)_minmax(0,1fr)] lg:grid-rows-[auto_1fr]">
        <div className="grid content-start justify-items-start gap-4 lg:row-span-2">
          <p className={SPOKEN}>{words.question}</p>
          <Button variant="outline" onClick={isAudible ? stop : listen}>
            {isAudible ? (
              <SquareIcon className="size-3.5 fill-current" />
            ) : (
              <PlayIcon className="fill-current" />
            )}
            {isAudible ? words.stop : words.hear}
            {!isAudible && (
              <span className="font-mono text-xs font-normal">0:{Math.round(LENGTH.asking)}</span>
            )}
          </Button>
        </div>

        <ul
          aria-label={words.steps}
          className={cn(
            "grid content-start gap-3 text-sm lg:col-start-3",
            FADE,
            !scene.hasLookedUp && HIDDEN,
          )}
        >
          {words.lookups.map(({ label, summary }) => (
            <li key={label} className="flex gap-2.5">
              <Lamp state="done" className="mt-[0.2rem]" />
              <span className="grid">
                <span className="font-semibold">{label}</span>
                <span className="text-muted-foreground">{summary}</span>
              </span>
            </li>
          ))}
        </ul>

        <section
          aria-labelledby={titleId}
          className={cn(
            PROPOSAL,
            "self-start lg:col-start-2 lg:row-span-2 lg:row-start-1",
            FADE,
            scene.outcome && "border-border bg-card",
            !scene.hasCard && HIDDEN,
          )}
        >
          <Proposal
            titleId={titleId}
            lamp={scene.outcome === null ? "wait" : scene.outcome === "approved" ? "done" : "skipped"}
            words={scene.outcome === null ? card.needsOk : card[scene.outcome]}
            title={card.title}
            facts={card.facts}
          >
            {scene.outcome === null ? (
              <>
                <Button variant="wait" onClick={() => (decide("approved"), goOnAt(again))}>
                  {card.approve}
                </Button>
                <Button variant="outline" onClick={() => (decide("declined"), goOnAt(again))}>
                  {card.decline}
                </Button>
              </>
            ) : (
              <Button id={again} variant="outline" onClick={startOver}>
                {card.startOver}
              </Button>
            )}
          </Proposal>
        </section>

        {/* All three answers have the same place, so that nothing jumps when another one is given. */}
        <div className="grid content-start lg:col-start-3 lg:row-start-2">
          {(Object.keys(said) as Part[]).map((one) => (
            <p key={one} className={cn(SPOKEN, "col-start-1 row-start-1", one !== part && "invisible")}>
              {said[one].map((sentence, index) => {
                const isCurrent = scene.isSpeaking && index === scene.said - 1;
                // The card says the same as the second half of the question.
                const isDetail = one === "asking" && index > 0;
                return (
                  <span
                    key={sentence}
                    className={cn(
                      "transition-[color,opacity] duration-200",
                      isDetail && "mt-2 block text-base font-normal",
                      index >= scene.said && "opacity-0",
                      !isCurrent && (scene.isSpeaking || isDetail) && "text-muted-foreground",
                    )}
                  >
                    {sentence}{" "}
                  </span>
                );
              })}
            </p>
          ))}
        </div>
      </div>

      <p className="max-w-3xl text-sm text-muted-foreground">{words.note}</p>
      {/* For those who do not see what a key has changed. Not while the recording says it aloud. */}
      <p role="status" className="sr-only">
        {scene.outcome && !isAudible && `${card[scene.outcome]} ${said[scene.outcome].join(" ")}`}
      </p>
    </section>
  );
}

const SPOKEN = "text-lg leading-snug font-semibold text-pretty lg:text-xl lg:leading-snug";
const FADE = "transition-[opacity,visibility] duration-300";
const HIDDEN = "invisible opacity-0";

/** After so many seconds without a move, the sound will not come any more. */
const PATIENCE = 3;

/** Plays the recording. Without its sound, it runs just as fast. */
function useRecording() {
  const [part, setPart] = useState<Part>("asking");
  const [scene, setScene] = useState<Scene>(WAITING);
  const [isRunning, setRunning] = useState(false);
  const [isAudible, setAudible] = useState(false);
  const clock = useRef<{ sound: HTMLAudioElement | null; began: number }>({ sound: null, began: 0 });

  const position = useCallback(() => {
    const { sound, began } = clock.current;
    return sound ? sound.currentTime : (performance.now() - began) / 1000;
  }, []);
  const level = useCallback(
    () => (isRunning ? loudnessAt(part, position()) : 0),
    [isRunning, part, position],
  );

  const silence = useCallback(() => {
    clock.current.sound?.pause();
    clock.current.sound = null;
  }, []);
  useEffect(() => silence, [silence]);

  const finish = useCallback(
    (last: Part) => {
      silence();
      setRunning(false);
      setScene(sceneAt(last, LENGTH[last]));
    },
    [silence],
  );

  useEffect(() => {
    if (!isRunning) return;
    let last = { at: -1, seen: 0 };
    let frame = requestAnimationFrame(function look(now) {
      const { sound } = clock.current;
      const at = position();
      if (sound ? sound.ended : at >= LENGTH[part]) return finish(part);
      if (at !== last.at) last = { at, seen: now };
      else if (sound && now - last.seen > PATIENCE * 1000) {
        // The network, or headphones that have gone. The words go on alone.
        sound.pause();
        clock.current = { sound: null, began: now - at * 1000 };
      }
      // Nothing is drawn again as long as this is still the same scene.
      setScene(sceneAt(part, at));
      frame = requestAnimationFrame(look);
    });
    return () => cancelAnimationFrame(frame);
  }, [finish, isRunning, part, position]);

  function start(next: Part, withSound: boolean) {
    silence();
    const sound = withSound ? new Audio(`/landing/${next}.mp3`) : null;
    clock.current = { sound, began: performance.now() };
    sound?.play().catch(() => {
      // Somebody has pressed another key in the meantime, or it cannot be played: the words are there anyway.
      if (clock.current.sound === sound) clock.current = { sound: null, began: performance.now() };
    });
    setPart(next);
    setScene(sceneAt(next, 0));
    setRunning(true);
    setAudible(withSound);
  }

  return {
    part,
    scene,
    /** The visitor has chosen to hear it. */
    isAudible: isAudible && isRunning,
    level,
    listen: () => start("asking", true),
    stop: () => {
      setAudible(false);
      finish(part);
    },
    decide: (outcome: "approved" | "declined") => start(outcome, isAudible),
    startOver: () => {
      setPart("asking");
      finish("asking");
    },
  };
}
