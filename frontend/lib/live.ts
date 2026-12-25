"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import { api, unwrap } from "@/lib/api-client";
import { openSocket } from "@/lib/socket";

/** What has to be loaded again when something changes. Messages never carry the data itself. */
export const AFFECTED: Record<string, string[]> = {
  "task.changed": ["tasks", "task", "client", "clients", "activity"],
  "client.changed": ["clients", "client", "activity"],
  "document.changed": ["documents", "document", "article"],
  "run.changed": ["runs", "run", "activity"],
  "workflows.changed": ["workflows", "workflow"],
  "teams.changed": ["teams", "colleagues", "me"],
  "settings.changed": ["settings", "me"],
  "tools.changed": ["status", "tools"],
  "assistant.changed": ["assistant", "status"],
  "draft.changed": ["assistant"],
  "conversation.changed": ["conversations", "conversation"],
  "notification.created": ["notifications"],
  "notifications.read": ["notifications"],
};

/** One change brings several messages. */
const TOGETHER_MS = 30;
/** While a lot is going on, everything is loaded again twice a second at most. */
const BREATHER_MS = 500;

/** Collects what has to be loaded again, and then loads it all at once. */
export function collector(load: (kinds: string[]) => void) {
  const due = new Set<string>();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let last = -Infinity;
  return {
    add(kinds: string[]) {
      for (const kind of kinds) due.add(kind);
      if (!due.size) return;
      timer ??= setTimeout(
        () => {
          const kinds = [...due];
          due.clear();
          timer = undefined;
          last = performance.now();
          load(kinds);
        },
        Math.max(TOGETHER_MS, last + BREATHER_MS - performance.now()),
      );
    },
    stop: () => clearTimeout(timer),
  };
}

const LONGEST_PAUSE = 30_000;
/** Some company networks let the connection begin, and then nothing arrives. */
const PATIENCE = 10_000;

/** Keeps the page up to date while colleagues, workflows or the assistant change things. */
export function useLiveUpdates() {
  const queries = useQueryClient();

  useEffect(() => {
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let ready = false;
    let failures = 0;
    let missedSomething = false;
    let stopped = false;
    const news = collector((kinds) => {
      for (const kind of kinds) void queries.invalidateQueries({ queryKey: [kind] });
    });

    async function connect() {
      ready = false;
      try {
        const { ticket } = await unwrap(api.POST("/api/v1/live/ticket"));
        if (stopped) return;
        socket = openSocket("/api/v1/live", ticket);
        socket.onmessage = (message) => receive(JSON.parse(String(message.data)));
        socket.onclose = () => {
          clearTimeout(timer);
          // The server can be reached, only not this way. Then we have to look for ourselves now and then.
          if (!ready) void queries.invalidateQueries();
          reconnect();
        };
        timer = setTimeout(() => !ready && socket?.close(), PATIENCE);
      } catch {
        reconnect();
      }
    }

    function reconnect() {
      if (stopped) return;
      missedSomething = true;
      // Spread out, so that a restarted server is not met by everyone at once.
      const pause = Math.min(1000 * 2 ** failures++, LONGEST_PAUSE) * (0.5 + Math.random() / 2);
      timer = setTimeout(connect, pause);
    }

    function receive(message: { type: string }) {
      if (message.type === "ready") {
        ready = true;
        failures = 0;
        if (missedSomething) void queries.invalidateQueries();
        missedSomething = false;
        return;
      }
      news.add(AFFECTED[message.type] ?? []);
    }

    void connect();
    return () => {
      stopped = true;
      news.stop();
      clearTimeout(timer);
      if (socket) {
        socket.onclose = null;
        socket.close();
      }
    };
  }, [queries]);
}
