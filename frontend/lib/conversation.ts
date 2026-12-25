import type { QueryClient } from "@tanstack/react-query";

import { randomId } from "@/lib/utils";
import type { AgentEvent, Conversation, ConversationDetail, Message, ToolCall, Via } from "@/types";

/*
 * Conversations live in the query cache. While the assistant works, its events change them there,
 * so that chat and voice mode, and the lists next to them, always show the same thing.
 */

export const conversationKey = (id: string) => ["conversation", id];

/** Stands in for a message until the server's own copy is loaded. */
export function localMessage(role: Message["role"], text: string, via: Via): Message {
  return {
    id: `local-${randomId()}`,
    role,
    via,
    parts: text ? [{ type: "text", text }] : [],
    stop_reason: null,
    model: null,
    rating: null,
    created_at: new Date().toISOString(),
  };
}

function change(
  queries: QueryClient,
  id: string,
  how: (conversation: ConversationDetail) => ConversationDetail,
) {
  queries.setQueryData<ConversationDetail>(conversationKey(id), (known) => known && how(known));
}

/** The assistant has begun, and perhaps the conversation exists only since now. */
export function begin(queries: QueryClient, conversation: Conversation) {
  // What is being loaded right now is already old, and must not overwrite what comes from here on.
  void queries.cancelQueries({ queryKey: conversationKey(conversation.id) });
  queries.setQueryData<ConversationDetail>(conversationKey(conversation.id), (known) => ({
    ...conversation,
    messages: known?.messages ?? [],
    // That is for work which this tab does not follow itself.
    is_working: false,
  }));
}

/** This tab has lost sight of the assistant, but it goes on. From now on the server is asked for the result. */
export function loseSight(queries: QueryClient, id: string) {
  change(queries, id, (known) => ({ ...known, is_working: true }));
}

export function append(queries: QueryClient, id: string, message: Message) {
  change(queries, id, (known) => ({
    ...known,
    messages: [...known.messages.filter((one) => one.id !== message.id), message],
  }));
}

const withCall = (messages: Message[], call: ToolCall): Message[] =>
  messages.map((message) => ({
    ...message,
    parts: message.parts.map((part) =>
      part.type === "tool" && part.call.id === call.id ? { ...part, call } : part,
    ),
  }));

export function replaceCall(queries: QueryClient, id: string, call: ToolCall) {
  change(queries, id, (known) => ({ ...known, messages: withCall(known.messages, call) }));
}

/** Loads the server's own version, for example after a run. */
export function refresh(queries: QueryClient, id: string | null) {
  if (id) void queries.invalidateQueries({ queryKey: conversationKey(id) });
  void queries.invalidateQueries({ queryKey: ["conversations"] });
}

/** What the assistant is doing right now, and what is not yet part of the conversation. */
export type Progress = {
  /** What it is writing at this moment. */
  text: string;
  /** What it says about its progress. */
  note: string | null;
  /** The action it is putting together. */
  preparing: string | null;
};

export const NOTHING_YET: Progress = { text: "", note: null, preparing: null };

/** What an event changes about the messages. */
export function messagesAfter(event: AgentEvent, messages: Message[]): Message[] {
  switch (event.event) {
    case "message.completed": {
      const { message } = event.data;
      return [...messages.filter((one) => one.id !== message.id), message];
    }
    case "tool.started":
    case "tool.finished":
      return withCall(messages, event.data.call);
    default:
      return messages;
  }
}

/** What an event changes about the progress. */
export function progressAfter(event: AgentEvent, progress: Progress): Partial<Progress> {
  switch (event.event) {
    case "text.delta":
      return { text: progress.text + event.data.text, preparing: null };
    case "text.reset":
      return { text: "", preparing: null };
    case "note":
      return { note: event.data.text };
    case "tool.preparing":
      return { preparing: event.data.title };
    case "message.completed":
      return NOTHING_YET;
    default:
      return {};
  }
}

/** Applies an event to the conversation, and returns what it changes about the progress. */
export function applyEvent(
  queries: QueryClient,
  id: string,
  event: AgentEvent,
  progress: Progress,
): Partial<Progress> {
  change(queries, id, (known) => {
    const messages = messagesAfter(event, known.messages);
    return messages === known.messages ? known : { ...known, messages };
  });
  return progressAfter(event, progress);
}

/** The last word is not the assistant's: it was stopped, or something went wrong. */
export function isUnanswered({ messages, is_working }: ConversationDetail): boolean {
  const last = messages.at(-1);
  if (!last || is_working) return false;
  if (last.role === "user") return true;
  const calls = last.parts.flatMap((part) => (part.type === "tool" ? [part.call] : []));
  return calls.length > 0 && !calls.some(({ status }) => status === "pending_approval");
}

/** The actions that wait for a decision. Only the last message can have some. */
export function openCalls(conversation: ConversationDetail | undefined): ToolCall[] {
  return (conversation?.messages.at(-1)?.parts ?? []).flatMap((part) =>
    part.type === "tool" && part.call.status === "pending_approval" ? [part.call] : [],
  );
}
