import type { Conversation, ConversationDetail, Message, ToolCall } from "@/types";

/* Invented data, only for these tests. */

const NOW = "2026-12-23T12:00:00Z";
let count = 0;

export const toolCall = (values: Partial<ToolCall> = {}): ToolCall => ({
  id: `call-${++count}`,
  tool_name: "search_tasks",
  label: "Search tasks",
  input: {},
  preview: [],
  status: "running",
  permission: "auto",
  approval_reason: null,
  decided_at: null,
  decided_via: null,
  summary: null,
  links: [],
  duration_ms: null,
  created_at: NOW,
  ...values,
});

export const message = (
  role: Message["role"],
  content: string | ToolCall[],
  values: Partial<Message> = {},
): Message => ({
  id: `message-${++count}`,
  role,
  via: "chat",
  parts:
    typeof content === "string"
      ? [{ type: "text", text: content }]
      : content.map((call) => ({ type: "tool", call })),
  stop_reason: null,
  model: null,
  rating: null,
  created_at: NOW,
  ...values,
});

export const conversation = (values: Partial<Conversation> = {}): Conversation => ({
  id: "c1",
  title: "Printer",
  channel: "chat",
  status: "idle",
  pinned: false,
  created_at: NOW,
  last_message_at: NOW,
  ...values,
});

export const conversationWith = (
  messages: Message[],
  values: Partial<ConversationDetail> = {},
): ConversationDetail => ({ ...conversation(), messages, is_working: false, ...values });
