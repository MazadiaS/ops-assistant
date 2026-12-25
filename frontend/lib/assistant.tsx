"use client";

import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import { api, ApiError, streamEvents, unwrap } from "@/lib/api-client";
import {
  append,
  applyEvent,
  begin,
  conversationKey,
  localMessage,
  loseSight,
  NOTHING_YET,
  refresh,
  replaceCall,
  type Progress,
} from "@/lib/conversation";
import { useDraft, useDrafts, type Drafts } from "@/lib/drafts";
import { FIELD, focusSoon } from "@/lib/focus";
import { notify } from "@/lib/notify";
import { spoken } from "@/lib/speak";
import { Store } from "@/lib/store";
import type { AgentEvent, Conversation, ConversationDetail, ToolCall } from "@/types";

/** The assistant at work on one conversation. Finished messages live in the query cache, not here. */
export type Run = Progress & {
  state: "running" | "stopping" | "failed";
  /** What the person wrote, until the server has it. */
  sending: string | null;
  error: ApiError | null;
  startedAt: number;
};

/** Where a run belongs: a conversation, or without an id the one that the server has not created yet. */
export const placeOf = (conversationId: string | null) => `chat/${conversationId ?? "new"}`;

/** For an answer that this tab does not follow: from before a reload, or begun in another tab. */
const ELSEWHERE: Run = { ...NOTHING_YET, state: "running", sending: null, error: null, startedAt: 0 };

const started = (): Run => ({
  ...NOTHING_YET,
  state: "running",
  sending: null,
  error: null,
  startedAt: Date.now(),
});

/** How often and how long to wait while the server is still winding up what we have just stopped. */
const BUSY_TRIES = 6;
const BUSY_PAUSE_MS = 500;

/**
 * All runs of this browser tab. It sits above the pages, so the assistant keeps
 * working, and its answer keeps arriving, while the person looks at something else.
 */
export class AssistantRuns extends Store {
  private runs = new Map<string, Run>();
  /** How to stop each of them. */
  private stoppers = new Map<string, () => void>();
  private frame: number | null = null;
  /** The conversation that came out of the last message to a new one. */
  private created: string | null = null;

  constructor(
    private queries: QueryClient,
    private drafts: Drafts,
  ) {
    super();
  }

  get = (place: string): Run | null => this.runs.get(place) ?? null;

  private isBusy(place: string): boolean {
    const run = this.runs.get(place);
    return run !== undefined && run.state !== "failed";
  }

  isWorking = (): boolean => [...this.runs.keys()].some((place) => this.isBusy(place));

  getCreated = (): string | null => this.created;

  /** Tells the page of a new conversation once where to go on. */
  forgetCreated() {
    this.created = null;
  }

  /** False when the assistant is still busy there. Then the message waits in the field, and is not lost. */
  send(conversationId: string | null, text: string): boolean {
    const place = placeOf(conversationId);
    if (this.isBusy(place)) {
      this.write(place, this.drafts.get(place), text);
      return false;
    }
    this.created = null;
    void this.follow(conversationId, "/api/v1/chat", {
      sending: text,
      body: { message: text, conversation_id: conversationId },
    });
    return true;
  }

  /** Leaves a question in the field for a new conversation, below what is already there. */
  propose(question: string) {
    const place = placeOf(null);
    const draft = this.drafts.get(place);
    if (!draft?.includes(question)) this.write(place, draft, question);
  }

  private write(place: string, ...texts: (string | null | undefined)[]) {
    this.drafts.set(place, texts.filter(Boolean).join("\n\n"));
  }

  async decide(conversationId: string, call: ToolCall, approved: boolean) {
    if (this.isBusy(placeOf(conversationId))) return;
    replaceCall(this.queries, conversationId, { ...call, status: approved ? "running" : "declined" });
    const path = `/api/v1/chat/actions/${call.id}/decision`;
    // If the answer has not arrived, the question is still open.
    const putBack = () => replaceCall(this.queries, conversationId, call);
    await this.follow(conversationId, path, { body: { approved }, onRefused: putBack });
  }

  retry(conversationId: string) {
    void this.follow(conversationId, `/api/v1/chat/conversations/${conversationId}/retry`, {});
  }

  /** The server finishes the current step first. What it has written until then arrives as usual. */
  stop(conversationId: string | null) {
    const place = placeOf(conversationId);
    if (!this.runs.has(place)) {
      if (conversationId) void this.askToStop(conversationId);
    } else if (this.runs.get(place)?.state === "running") {
      this.change(place, { state: "stopping" });
      this.stoppers.get(place)?.();
    }
  }

  private async askToStop(conversationId: string) {
    try {
      await unwrap(
        api.POST("/api/v1/chat/conversations/{conversation_id}/stop", {
          params: { path: { conversation_id: conversationId } },
        }),
      );
    } catch {
      notify.error(spoken()("The assistant could not be stopped, because the server did not answer."));
      if (this.runs.get(placeOf(conversationId))?.state === "stopping")
        this.change(placeOf(conversationId), { state: "running" });
    }
  }

  /** Forget an error once the person has seen it. */
  dismiss(place: string) {
    if (this.runs.get(place)?.state !== "failed") return;
    this.runs.delete(place);
    this.notify();
  }

  private async follow(
    conversationId: string | null,
    path: string,
    { sending = null, body, onRefused }: { sending?: string | null; body?: unknown; onRefused?: () => void },
  ) {
    let at = placeOf(conversationId);
    if (this.isBusy(at)) return;
    let id = conversationId;
    let hasStarted = false;
    const wasStopped = () => this.runs.get(at)?.state === "stopping";
    // Before it has started there is nothing to stop yet. Then it happens as soon as it has.
    this.stoppers.set(at, () => hasStarted && id && void this.askToStop(id));
    this.runs.set(at, { ...started(), sending });
    this.notify();

    let outcome: "finished" | "lost" | ApiError = "lost";
    try {
      for await (const event of this.connect(path, body, wasStopped)) {
        if (event.event === "run.started") {
          id = event.data.conversation.id;
          at = this.begin(at, event.data.conversation);
          hasStarted = true;
          if (wasStopped()) void this.askToStop(id);
        } else if (event.event === "run.finished") outcome = "finished";
        else if (event.event === "error")
          outcome = new ApiError(event.data.retryable ? 503 : 409, event.data.code, event.data.message);
        else if (id) {
          const change = applyEvent(this.queries, id, event, this.runs.get(at) ?? started());
          const isStored = event.event === "message.completed" && event.data.message.role === "user";
          this.change(at, isStored ? { ...change, sending: null } : change);
        }
      }
    } catch (error) {
      // Once it has started, an error from the server is an event. This is one of the connection.
      if (!hasStarted)
        outcome = error instanceof ApiError ? error : new ApiError(0, "unknown", String(error));
    }

    this.stoppers.delete(at);
    const goesOnAlone = hasStarted && outcome === "lost" && !wasStopped();
    // The server never got the message, or was stopped before it had it. Nobody should have to type it again.
    const unsent = this.runs.get(at)?.sending;
    if (unsent && !goesOnAlone) this.write(at, unsent, this.drafts.get(at));
    if (!hasStarted) onRefused?.();
    if (goesOnAlone && id) loseSight(this.queries, id);
    if (goesOnAlone || wasStopped() || outcome === "finished") {
      this.runs.delete(at);
    } else {
      const lost = new ApiError(
        503,
        "lost",
        spoken()("The connection was lost before the assistant could begin."),
      );
      this.runs.set(at, { ...started(), state: "failed", error: outcome === "lost" ? lost : outcome });
    }
    this.notify();
    refresh(this.queries, id);
  }

  // --- By voice ------------------------------------------------------------------

  /** The conversation that somebody is talking in, while the assistant works on it. */
  private spoken: string | null = null;

  /**
   * The voice mode has a connection of its own. What the assistant does there goes the same way
   * as in writing, and so it can be seen everywhere. Returns the conversation it belongs to.
   */
  hear(event: AgentEvent, stop: () => void): string | null {
    if (event.event === "run.started") {
      const { conversation } = event.data;
      this.spoken = conversation.id;
      begin(this.queries, conversation);
      this.stoppers.set(placeOf(conversation.id), stop);
      this.runs.set(placeOf(conversation.id), started());
      this.notify();
      return conversation.id;
    }
    const id = this.spoken;
    if (!id) return null;
    const at = placeOf(id);
    if (event.event === "run.finished") this.hearNoMore();
    else if (event.event === "error") {
      const { code, message, retryable } = event.data;
      this.hearNoMore();
      this.runs.set(at, {
        ...started(),
        state: "failed",
        error: new ApiError(retryable ? 503 : 409, code, message),
      });
      this.notify();
    } else this.change(at, applyEvent(this.queries, id, event, this.runs.get(at) ?? started()));
    return id;
  }

  /** The answer is complete, or it was interrupted. */
  hearNoMore() {
    const id = this.spoken;
    if (!id) return;
    this.spoken = null;
    this.keepWhatWasWritten(id);
    this.runs.delete(placeOf(id));
    this.stoppers.delete(placeOf(id));
    this.notify();
    // After an interruption the server first stores what was said so far.
    setTimeout(() => !this.isBusy(placeOf(id)) && refresh(this.queries, id), 400);
  }

  private keepWhatWasWritten(conversationId: string) {
    const text = this.runs.get(placeOf(conversationId))?.text.trim();
    if (text)
      append(this.queries, conversationId, {
        ...localMessage("assistant", text, "chat"),
        stop_reason: "interrupted",
      });
  }

  private async *connect(path: string, body: unknown, wasStopped: () => boolean) {
    for (let tries = 1; ; tries++) {
      try {
        yield* streamEvents<AgentEvent>(path, { body });
        return;
      } catch (error) {
        const busy = error instanceof ApiError && error.code === "busy";
        if (!busy || tries === BUSY_TRIES) throw error;
        await new Promise((resolve) => setTimeout(resolve, BUSY_PAUSE_MS));
        if (wasStopped()) return;
      }
    }
  }

  /** The server is at work. A new conversation gets its real place. */
  private begin(place: string, conversation: Conversation): string {
    begin(this.queries, conversation);
    const here = placeOf(conversation.id);
    const run = this.runs.get(place) ?? started();
    if (place !== here) {
      const stop = this.stoppers.get(place)!;
      this.runs.delete(place);
      this.stoppers.delete(place);
      this.stoppers.set(here, stop);
      this.created = conversation.id;
      this.write(here, this.drafts.get(place));
      this.write(place);
      void this.queries.invalidateQueries({ queryKey: ["conversations"] });
    }
    this.runs.set(here, run);
    this.notify();
    return here;
  }

  private change(place: string, change: Partial<Run>) {
    const run = this.runs.get(place);
    if (!run) return;
    this.runs.set(place, { ...run, ...change });
    this.notify();
  }

  /** Words arrive faster than a screen can show them: once per frame is enough. */
  private notify() {
    this.frame ??= requestAnimationFrame(() => {
      this.frame = null;
      this.tell();
    });
  }
}

// --- For components ---------------------------------------------------------------

const RunsContext = createContext<AssistantRuns | null>(null);

export function AssistantRunsProvider({ children }: { children: ReactNode }) {
  const queries = useQueryClient();
  const drafts = useDrafts();
  const [runs] = useState(() => new AssistantRuns(queries, drafts));
  return <RunsContext.Provider value={runs}>{children}</RunsContext.Provider>;
}

export function useAssistantRuns(): AssistantRuns {
  const runs = useContext(RunsContext);
  if (!runs) throw new Error("useAssistantRuns needs an AssistantRunsProvider above it");
  return runs;
}

export function useRun(conversationId: string | null): Run | null {
  const runs = useAssistantRuns();
  const place = placeOf(conversationId);
  return useSyncExternalStore(
    runs.subscribe,
    () => runs.get(place),
    () => null,
  );
}

/** The assistant at work in a conversation, whether this tab follows it or not. */
export function useWork(conversation: ConversationDetail | undefined, id: string | null): Run | null {
  return useRun(id) ?? (conversation?.is_working ? ELSEWHERE : null);
}

export function useMessageDraft(conversationId: string | null) {
  return useDraft(placeOf(conversationId));
}

export function useIsAssistantWorking(): boolean {
  const runs = useAssistantRuns();
  return useSyncExternalStore(runs.subscribe, runs.isWorking, () => false);
}

export function useCreatedConversation(): string | null {
  const runs = useAssistantRuns();
  return useSyncExternalStore(runs.subscribe, runs.getCreated, () => null);
}

/** Asks the assistant from anywhere, in a new conversation, and goes there. */
export function useAsk() {
  const runs = useAssistantRuns();
  const router = useRouter();
  return useCallback(
    (question: string) => {
      runs.propose(question);
      router.push("/chat");
      focusSoon(FIELD.message);
    },
    [router, runs],
  );
}

export function useConversation(id: string | null) {
  const run = useRun(id);
  return useQuery({
    queryKey: conversationKey(id ?? "new"),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/chat/conversations/{conversation_id}", {
          params: { path: { conversation_id: id! } },
          signal,
        }),
      ),
    // During a run the events are ahead of whatever the server would answer.
    enabled: id !== null && (run === null || run.state === "failed"),
    // Usually a live event says that it is finished. This is for when the connection is just as bad there.
    refetchInterval: ({ state }) => (state.data?.is_working ? 3000 : false),
  });
}
