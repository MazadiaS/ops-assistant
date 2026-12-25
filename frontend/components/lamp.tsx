import { cn } from "@/lib/utils";

export type LampState = "off" | "on" | "paused" | "busy" | "wait" | "done" | "failed" | "skipped";

/**
 * The state of something, in a colour and in a shape: some people cannot tell the colours apart.
 * The words for it always stand next to it, so screen readers do not need the picture.
 */
export function Lamp({ state, className }: { state: LampState; className?: string }) {
  return (
    <svg viewBox="0 0 14 14" aria-hidden className={cn("size-3.5 shrink-0", COLOR[state], className)}>
      {state === "off" && (
        <circle cx="7" cy="7" r="4.75" fill="none" stroke="currentColor" strokeWidth="1.5" />
      )}
      {state === "on" && (
        <>
          <circle cx="7" cy="7" r="4.75" fill="none" stroke="currentColor" strokeWidth="1.5" />
          <path d="M7 2.25a4.75 4.75 0 0 1 0 9.5z" fill="currentColor" />
        </>
      )}
      {state === "paused" && (
        <>
          <circle cx="7" cy="7" r="4.75" fill="none" stroke="currentColor" strokeWidth="1.5" />
          <path d="M5.9 5.3v3.4M8.1 5.3v3.4" stroke="currentColor" strokeWidth="1.25" />
        </>
      )}
      {state === "busy" && <circle cx="7" cy="7" r="5" fill="currentColor" className="lamp-busy" />}
      {state === "wait" && (
        <>
          <circle cx="7" cy="7" r="6" fill="currentColor" />
          <path d="M5.5 4.75v4.5M8.5 4.75v4.5" stroke="var(--wait-foreground)" strokeWidth="1.5" />
        </>
      )}
      {state === "done" && (
        <>
          <circle cx="7" cy="7" r="6" fill="currentColor" />
          <path d="m4.4 7.2 1.8 1.8 3.5-3.9" fill="none" stroke="var(--card)" strokeWidth="1.5" />
        </>
      )}
      {state === "failed" && (
        <>
          <circle cx="7" cy="7" r="6" fill="currentColor" />
          <path d="m5 5 4 4M9 5 5 9" stroke="var(--card)" strokeWidth="1.5" />
        </>
      )}
      {state === "skipped" && (
        <>
          <circle cx="7" cy="7" r="4.75" fill="none" stroke="currentColor" strokeWidth="1.5" />
          <path d="M4.6 7h4.8" stroke="currentColor" strokeWidth="1.5" />
        </>
      )}
    </svg>
  );
}

const COLOR: Record<LampState, string> = {
  off: "text-input",
  on: "text-primary",
  paused: "text-muted-foreground",
  busy: "text-primary",
  wait: "text-wait",
  done: "text-done",
  failed: "text-destructive",
  skipped: "text-input",
};
