"use client";

import { MicIcon, MicOffIcon, PhoneOffIcon, Settings2Icon, SquareIcon } from "lucide-react";
import { useEffect, useRef, type KeyboardEvent, type Ref } from "react";

import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";
import { Menu, MenuChoice, MenuContent, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { Segments } from "@/components/ui/segments";
import { useVoice } from "@/components/voice/voice-provider";
import { FIELD } from "@/lib/focus";
import { useChosenMicrophone, useMicrophones } from "@/lib/microphones";
import type { Plain } from "@/lib/speak";
import { cn } from "@/lib/utils";
import { isMicrophoneOpen, shownState, type ShownState, type VoiceView } from "@/lib/voice";
import type { VoiceMode } from "@/types";

const MODES: { value: VoiceMode; label: Plain; hint: Plain }[] = [
  {
    value: "push_to_talk",
    label: "mode::Hold to talk",
    hint: "The microphone is only open while you hold the key. Good for an office.",
  },
  {
    value: "continuous",
    label: "Open microphone",
    hint: "Just talk, as on the phone, and interrupt when you like. Good for a quiet room or a headset.",
  },
];

export function ModeChoice({ value, onChange }: { value: VoiceMode; onChange: (mode: VoiceMode) => void }) {
  const t = useT();
  return (
    <Segments
      label={t("How to talk")}
      value={value}
      onChange={onChange}
      options={MODES.map(({ value, label, hint }) => ({ value, label: t(label), title: t(hint) }))}
    />
  );
}

export function ModeHint({ mode }: { mode: VoiceMode }) {
  const t = useT();
  return (
    <p className="max-w-lg text-sm text-muted-foreground">
      {t(MODES.find(({ value }) => value === mode)!.hint)}
      {mode === "push_to_talk" && (
        <span className="pointer-coarse:hidden"> {t("Instead of the key you can hold the space bar.")}</span>
      )}
    </p>
  );
}

export const STATE_WORDS: Record<ShownState, Plain> = {
  connecting: "Connecting…",
  idle: "voice::Ready",
  listening: "voice::Listening",
  hearing: "voice::Hears you",
  transcribing: "voice::Understanding…",
  thinking: "Thinking…",
  working: "voice::Working on it…",
  speaking: "voice::Speaking",
  awaiting_approval: "Needs your OK",
};

/** The place of a key press belongs to something else: somebody types there, or presses another key. */
const isTaken = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  target.closest(
    "input, textarea, select, button, a, summary, [role=menu], [role=dialog], [contenteditable]",
  ) !== null;

/**
 * The key for the microphone. Orange means open: it is heard what somebody says.
 * In push-to-talk mode it has to be held, or tapped to keep it on. With an open microphone it mutes.
 */
export function MicKey({
  view,
  isLarge,
  ref,
}: {
  view: VoiceView;
  isLarge?: boolean;
  ref?: Ref<HTMLButtonElement>;
}) {
  const t = useT();
  const voice = useVoice();
  const isOpen = isMicrophoneOpen(view);
  const isHeld = view.mode === "push_to_talk";
  const isLive = view.phase === "live";
  const words = isHeld
    ? view.isTalking
      ? t("Listening…")
      : t("Hold to talk")
    : view.isMuted
      ? t("Unmute")
      : t("Mute");

  // While the key is held, the finger may slide off it. It counts when it is lifted, wherever that is.
  useEffect(() => {
    if (!isHeld) return;
    window.addEventListener("pointerup", voice.release);
    window.addEventListener("pointercancel", voice.release);
    window.addEventListener("blur", voice.release);
    return () => {
      window.removeEventListener("pointerup", voice.release);
      window.removeEventListener("pointercancel", voice.release);
      window.removeEventListener("blur", voice.release);
    };
  }, [isHeld, voice]);

  const isTalkKey = (event: KeyboardEvent) => event.key === " " || event.key === "Enter";
  const holding = isHeld && {
    onPointerDown: (event: React.PointerEvent) => event.button === 0 && voice.press(),
    onKeyDown: (event: KeyboardEvent) => {
      if (!isTalkKey(event)) return;
      event.preventDefault();
      if (!event.repeat) voice.press();
    },
    onKeyUp: (event: KeyboardEvent) => {
      if (!isTalkKey(event)) return;
      event.preventDefault();
      voice.release();
    },
    // A long press must not open the menu of the phone.
    onContextMenu: (event: React.MouseEvent) => event.preventDefault(),
  };

  return (
    <button
      ref={ref}
      id={isLarge ? FIELD.microphone : undefined}
      type="button"
      aria-disabled={!isLive || view.ears === "none"}
      aria-pressed={isOpen}
      aria-label={isLarge ? undefined : words}
      title={isLarge ? undefined : words}
      data-down={view.isTalking || undefined}
      onClick={isHeld ? undefined : voice.toggleMute}
      {...holding}
      className={cn(
        "key flex touch-none items-center justify-center gap-3 font-bold select-none aria-disabled:opacity-50",
        !isLarge && "size-9 shrink-0 rounded-md pointer-coarse:size-11",
        // A key that is held needs to be found without looking.
        // On a phone the words need the whole width in some languages.
        isLarge && !isHeld && "h-13 max-w-56 min-w-0 flex-1 gap-2 rounded-xl px-2",
        isLarge &&
          isHeld &&
          "h-18 max-w-60 min-w-0 flex-1 rounded-xl text-lg max-sm:flex-col max-sm:gap-0.5 max-sm:text-[0.95rem]",
        isOpen
          ? "bg-live text-live-foreground"
          : "bg-primary text-primary-foreground hover:bg-[color-mix(in_oklch,var(--primary),var(--foreground)_16%)]",
      )}
    >
      {view.isMuted && !isHeld ? (
        <MicOffIcon className={isLarge ? "size-6" : "size-4.5"} />
      ) : (
        <MicIcon className={isLarge ? "size-6" : "size-4.5"} />
      )}
      {isLarge && words}
    </button>
  );
}

/** The keys below the conversation. */
export function VoiceControls({ view, onHangUp }: { view: VoiceView; onHangUp: () => void }) {
  const t = useT();
  const voice = useVoice();
  const key = useRef<HTMLButtonElement>(null);
  const isHeld = view.mode === "push_to_talk";
  const isLive = view.phase === "live";
  const state = shownState(view);
  const isAtWork = ["thinking", "working", "speaking", "transcribing"].includes(state);

  useEffect(() => {
    if (isLive) key.current?.focus({ preventScroll: true });
  }, [isLive]);

  // The space bar works everywhere on the page, not only while the key has the focus.
  useEffect(() => {
    const down = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape" && !isTaken(event.target === key.current ? null : event.target)) {
        if (voice.get()?.isTalking) voice.cancel();
        else voice.interrupt();
      }
      if (event.key !== " " || !isHeld || isTaken(event.target)) return;
      event.preventDefault();
      if (!event.repeat) voice.press();
    };
    const up = (event: globalThis.KeyboardEvent) => {
      if (event.key !== " " || !isHeld || isTaken(event.target)) return;
      event.preventDefault();
      voice.release();
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, [isHeld, voice]);

  return (
    <div className="grid justify-items-center gap-4">
      <div className="flex w-full items-center justify-center gap-3">
        <Button
          variant="outline"
          size="icon"
          aria-label={t("Be quiet, and stop working")}
          title={t("Stop (Esc)")}
          aria-disabled={!isAtWork}
          onClick={voice.interrupt}
          className="size-12 pointer-coarse:size-13"
        >
          <SquareIcon className="size-4 fill-current" />
        </Button>
        <MicKey ref={key} view={view} isLarge />
        <Button
          variant="outline"
          size="icon"
          aria-label={t("Hang up")}
          title={t("Hang up")}
          onClick={onHangUp}
          className="size-12 text-destructive pointer-coarse:size-13"
        >
          <PhoneOffIcon className="size-4.5" />
        </Button>
      </div>
      <div className="flex items-center gap-2">
        <ModeChoice value={view.mode} onChange={(mode) => voice.setMode(mode)} />
        <MicrophoneMenu />
      </div>
    </div>
  );
}

const DEFAULT = "default";

function MicrophoneMenu() {
  const t = useT();
  const voice = useVoice();
  const [chosen, choose] = useChosenMicrophone();
  const microphones = useMicrophones(true);
  if (microphones.length < 2) return null;
  const value = microphones.some(({ id }) => id === chosen) ? chosen! : DEFAULT;
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={t("Choose the microphone")} title={t("Microphone")}>
          <Settings2Icon />
        </Button>
      </MenuTrigger>
      <MenuContent side="top" className="max-w-80">
        <MenuChoice
          label={t("Microphone")}
          value={value}
          onChange={(id) => {
            const next = id === DEFAULT ? null : id;
            choose(next);
            voice.setMicrophone(next);
          }}
          options={[
            { value: DEFAULT, label: t("The one of the system") },
            ...microphones.map(({ id, name }) => ({ value: id, label: name })),
          ]}
        />
        <MenuSeparator />
        <p className="max-w-72 px-2.5 py-1.5 text-xs text-muted-foreground">
          {t("Remembered on this device.")}
        </p>
      </MenuContent>
    </Menu>
  );
}
