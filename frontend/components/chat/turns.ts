import type { Message, ToolCall } from "@/types";

type Block =
  | { type: "text"; key: string; text: string }
  | { type: "note"; key: string; text: string }
  | { type: "calls"; key: string; calls: ToolCall[] };

/** A question and everything that came of it. The assistant often needs several steps for one answer. */
export type Turn<M extends Message = Message> = {
  key: string;
  question: M | null;
  steps: M[];
};

export function turnsOf<M extends Message>(messages: M[]): Turn<M>[] {
  const turns: Turn<M>[] = [];
  for (const message of messages) {
    if (message.role === "user") turns.push({ key: message.id, question: message, steps: [] });
    else if (turns.length) turns.at(-1)!.steps.push(message);
    else turns.push({ key: message.id, question: null, steps: [message] });
  }
  return turns;
}

/** The parts of an answer in their order. Actions that follow each other share one run sheet. */
export function blocksOf(steps: Message[]): Block[] {
  const blocks: Block[] = [];
  for (const step of steps) {
    step.parts.forEach((part, index) => {
      const key = `${step.id}/${index}`;
      const last = blocks.at(-1);
      if (part.type !== "tool") blocks.push({ type: part.type, key, text: part.text });
      else if (last?.type === "calls") last.calls.push(part.call);
      else blocks.push({ type: "calls", key, calls: [part.call] });
    });
  }
  return blocks;
}

export const textOf = (message: Message | null | undefined) =>
  (message?.parts ?? [])
    .flatMap((part) => (part.type === "text" ? [part.text] : []))
    .join("\n\n")
    .trim();
