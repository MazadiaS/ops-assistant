import { QueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiError, streamEvents } from "@/lib/api-client";
import { AssistantRuns, placeOf } from "@/lib/assistant";
import { conversationKey } from "@/lib/conversation";
import { Drafts } from "@/lib/drafts";
import type { AgentEvent, ConversationDetail } from "@/types";

import { conversation, conversationWith, message, toolCall } from "./fixtures";

vi.mock("sonner", () => ({ toast: { error: vi.fn(), info: vi.fn() } }));
vi.mock("@/lib/api-client", async (original) => ({
  ...(await original<typeof import("@/lib/api-client")>()),
  api: { POST: vi.fn() },
  streamEvents: vi.fn(),
}));

/** An answer of the server that the test writes itself, event by event. */
class Line {
  private events: AgentEvent[] = [];
  private over: Error | true | null = null;
  private wake: () => void = () => undefined;

  async *read() {
    while (true) {
      while (this.events.length) yield this.events.shift()!;
      if (this.over === true) return;
      if (this.over) throw this.over;
      await new Promise<void>((resolve) => (this.wake = resolve));
    }
  }

  /** The events have been worked through when this is done. */
  async send(...events: AgentEvent[]) {
    this.events.push(...events);
    this.wake();
    await settle();
  }

  async end(error: Error | true = true) {
    this.over = error;
    this.wake();
    await settle();
  }
}

const settle = async () => {
  for (let round = 0; round < 20; round++) await Promise.resolve();
};
const STARTED: AgentEvent = { event: "run.started", data: { conversation: conversation() } };
const FINISHED: AgentEvent = { event: "run.finished", data: { status: "idle" } };
const HERE = placeOf("c1");
const NEW = placeOf(null);

let runs: AssistantRuns;
let drafts: Drafts;
let queries: QueryClient;
let lines: Line[];

const stored = () => queries.getQueryData<ConversationDetail>(conversationKey("c1"));
const stops = () =>
  (vi.mocked(api.POST).mock.calls as unknown[][]).filter(([path]) => String(path).endsWith("/stop"));

beforeEach(() => {
  sessionStorage.clear();
  queries = new QueryClient();
  drafts = new Drafts("dana");
  runs = new AssistantRuns(queries, drafts);
  lines = [];
  vi.mocked(streamEvents).mockImplementation((() => {
    const line = new Line();
    lines.push(line);
    return line.read();
  }) as never);
  vi.mocked(api.POST).mockResolvedValue({
    data: null,
    response: new Response(null, { status: 204 }),
  } as never);
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("a question", () => {
  it("in a new conversation goes to its own place once the server has it", async () => {
    expect(runs.send(null, "What is overdue?")).toBe(true);
    expect(runs.get(NEW)).toMatchObject({ state: "running", sending: "What is overdue?" });
    await lines[0]!.send(STARTED);
    expect(runs.get(NEW)).toBeNull();
    expect(runs.getCreated()).toBe("c1");
    expect(runs.get(HERE)?.sending).toBe("What is overdue?");

    const question = message("user", "What is overdue?");
    await lines[0]!.send(
      { event: "message.completed", data: { message: question } },
      { event: "text.delta", data: { text: "Two tasks" } },
    );
    expect(runs.get(HERE)).toMatchObject({ sending: null, text: "Two tasks" });
    const answer = message("assistant", "Two tasks");
    await lines[0]!.send({ event: "message.completed", data: { message: answer } }, FINISHED);
    await lines[0]!.end();
    expect(runs.get(HERE)).toBeNull();
    expect(runs.isWorking()).toBe(false);
    expect(stored()?.messages).toEqual([question, answer]);
  });

  it("asked too early waits in the field, below what is already there", async () => {
    runs.send("c1", "First");
    drafts.set(HERE, "Something typed");
    expect(runs.send("c1", "Second")).toBe(false);
    expect(drafts.get(HERE)).toBe("Something typed\n\nSecond");
    expect(lines).toHaveLength(1);
  });

  it("comes back into the field when the server never got it", async () => {
    runs.send("c1", "The printer is broken");
    drafts.set(HERE, "And another thing");
    await lines[0]!.end(new ApiError(0, "offline", "The server can't be reached."));
    expect(runs.get(HERE)).toMatchObject({ state: "failed", error: { code: "offline" } });
    expect(drafts.get(HERE)).toBe("The printer is broken\n\nAnd another thing");
    runs.dismiss(HERE);
    expect(runs.get(HERE)).toBeNull();
  });

  it("does not come back when the server has it", async () => {
    runs.send("c1", "The printer is broken");
    const question = message("user", "The printer is broken");
    await lines[0]!.send(STARTED, { event: "message.completed", data: { message: question } });
    await lines[0]!.send({ event: "error", data: { code: "overloaded", message: "Later", retryable: true } });
    await lines[0]!.end();
    expect(drafts.get(HERE)).toBeUndefined();
    expect(runs.get(HERE)).toMatchObject({ state: "failed", error: { status: 503, code: "overloaded" } });
  });

  it("goes on without this tab when the connection is lost", async () => {
    runs.send("c1", "The printer is broken");
    await lines[0]!.send(STARTED, { event: "text.delta", data: { text: "Let me" } });
    await lines[0]!.end(new TypeError("network error"));
    // Not a failure: the server finishes the answer. From now on it is asked for the result.
    expect(runs.get(HERE)).toBeNull();
    expect(stored()?.is_working).toBe(true);
    expect(drafts.get(HERE)).toBeUndefined();
  });

  it("waits a moment when the server is still busy with what was just stopped", async () => {
    vi.useFakeTimers();
    runs.send("c1", "Something else");
    await lines[0]!.end(new ApiError(409, "busy", "One moment"));
    await vi.advanceTimersByTimeAsync(500);
    await lines[1]!.end(new ApiError(409, "busy", "One moment"));
    await vi.advanceTimersByTimeAsync(500);
    expect(runs.get(HERE)?.state).toBe("running");
    await lines[2]!.send(STARTED, FINISHED);
    await lines[2]!.end();
    expect(runs.get(HERE)).toBeNull();
  });

  it("is given up after some seconds, and is not lost", async () => {
    vi.useFakeTimers();
    runs.send("c1", "Something else");
    for (let tries = 0; tries < 6; tries++) {
      await lines[tries]!.end(new ApiError(409, "busy", "One moment"));
      await vi.advanceTimersByTimeAsync(500);
    }
    expect(lines).toHaveLength(6);
    expect(runs.get(HERE)).toMatchObject({ state: "failed", error: { code: "busy" } });
    expect(drafts.get(HERE)).toBe("Something else");
  });
});

describe("stopping", () => {
  it("happens as soon as there is something to stop", async () => {
    runs.send(null, "Hello");
    runs.stop(null);
    expect(runs.get(NEW)?.state).toBe("stopping");
    expect(stops()).toHaveLength(0);
    await lines[0]!.send(STARTED);
    expect(stops()).toHaveLength(1);
    runs.stop("c1");
    expect(stops()).toHaveLength(1);
    await lines[0]!.send({ event: "run.finished", data: { status: "idle" } });
    await lines[0]!.end();
    expect(runs.get(HERE)).toBeNull();
  });

  it("gives the question back if the server did not store it", async () => {
    runs.send("c1", "Hello");
    runs.stop("c1");
    await lines[0]!.end(new ApiError(0, "offline", "No connection"));
    expect(runs.get(HERE)).toBeNull();
    expect(drafts.get(HERE)).toBe("Hello");
  });

  it("does not pretend to work when the server cannot be reached", async () => {
    vi.mocked(api.POST).mockRejectedValue(new ApiError(0, "offline", "No connection"));
    runs.send("c1", "Hello");
    await lines[0]!.send(STARTED);
    runs.stop("c1");
    await settle();
    expect(toast.error).toHaveBeenCalledOnce();
    expect(runs.get(HERE)?.state).toBe("running");
  });

  it("works for an answer that another tab asked for", async () => {
    runs.stop("c1");
    await settle();
    expect(stops()).toHaveLength(1);
  });
});

describe("a decision", () => {
  const call = toolCall({ status: "pending_approval" });
  const status = () => {
    const part = stored()?.messages[0]?.parts[0];
    return part?.type === "tool" ? part.call.status : null;
  };

  beforeEach(() => {
    queries.setQueryData(conversationKey("c1"), conversationWith([message("assistant", [call])]));
  });

  it("can be seen at once, and is sent once", async () => {
    void runs.decide("c1", call, true);
    void runs.decide("c1", call, false);
    expect(status()).toBe("running");
    expect(vi.mocked(streamEvents).mock.calls).toEqual([
      [`/api/v1/chat/actions/${call.id}/decision`, { body: { approved: true } }],
    ]);
  });

  it.each([true, false])("that did not arrive is still open (approved: %s)", async (approved) => {
    void runs.decide("c1", call, approved);
    expect(status()).not.toBe("pending_approval");
    await lines[0]!.end(new ApiError(0, "unreachable", "The server can't be reached."));
    expect(status()).toBe("pending_approval");
    expect(runs.get(HERE)?.state).toBe("failed");
    void runs.decide("c1", call, approved);
    expect(streamEvents).toHaveBeenCalledTimes(2);
  });

  it("that has arrived is not open anymore, whatever happens to the connection", async () => {
    void runs.decide("c1", call, true);
    await lines[0]!.send(STARTED);
    await lines[0]!.end(new ApiError(0, "unreachable", "The server can't be reached."));
    expect(status()).toBe("running");
  });
});

describe("by voice", () => {
  const stop = vi.fn();
  const delta = (text: string): AgentEvent => ({ event: "text.delta", data: { text } });

  it("everything appears in the conversation as well", () => {
    expect(runs.hear(delta("too early"), stop)).toBeNull();
    expect(runs.hear(STARTED, stop)).toBe("c1");
    runs.hear(delta("Two tasks "), stop);
    expect(runs.get(HERE)?.text).toBe("Two tasks ");
    runs.stop("c1");
    expect(stop).toHaveBeenCalledOnce();
    runs.hear(FINISHED, stop);
    expect(runs.isWorking()).toBe(false);
  });

  it("what was said before an interruption stays", () => {
    runs.hear(STARTED, stop);
    runs.hear(delta("There are two"), stop);
    runs.hearNoMore();
    expect(stored()?.messages).toMatchObject([
      { role: "assistant", stop_reason: "interrupted", parts: [{ type: "text", text: "There are two" }] },
    ]);
    expect(runs.hear(delta("too late"), stop)).toBeNull();
    expect(stored()?.messages).toHaveLength(1);
  });

  it("an error is shown in the conversation", () => {
    runs.hear(STARTED, stop);
    runs.hear(
      { event: "error", data: { code: "budget", message: "The budget is used up.", retryable: false } },
      stop,
    );
    expect(runs.get(HERE)).toMatchObject({ state: "failed", error: { status: 409, code: "budget" } });
  });
});
