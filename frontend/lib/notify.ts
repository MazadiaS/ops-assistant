import { toast, type ExternalToast } from "sonner";

const SHORTEST_MS = 4_000;
/** For slow readers, and twice. */
const PER_LETTER_MS = 90;
/** Whoever is offered something has to decide. */
const WITH_A_CHOICE_MS = 9_000;

/** A short text goes soon, a long one or one with a button stays longer. While somebody points at it, it waits. */
export function durationOf(text: string, options?: ExternalToast): number {
  const said = text + (typeof options?.description === "string" ? options.description : "");
  return Math.max(options?.action ? WITH_A_CHOICE_MS : SHORTEST_MS, 1_500 + said.length * PER_LETTER_MS);
}

type Kind = "success" | "info" | "error";

const say = (kind: Kind) => (text: string, options?: ExternalToast) =>
  toast[kind](text, { duration: durationOf(text, options), ...options });

/** A message at the edge of the window, about something that has just happened. */
export const notify = { success: say("success"), info: say("info"), error: say("error") };
