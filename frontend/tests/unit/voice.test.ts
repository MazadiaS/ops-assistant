import { afterEach, beforeEach, describe, expect, it, test, vi } from "vitest";

import { api, ApiError } from "@/lib/api-client";
import type { AssistantRuns } from "@/lib/assistant";
import { openSocket } from "@/lib/socket";
import { isMicrophoneOpen, Voice, type VoicePreferences, type VoiceView } from "@/lib/voice";
import { VoiceProblem, type AudioListener } from "@/lib/voice-audio";
import type { VoiceCommand, VoiceEvent } from "@/types";

import { conversation } from "./fixtures";

vi.mock("@/lib/api-client", async (original) => ({
  ...(await original<typeof import("@/lib/api-client")>()),
  api: { POST: vi.fn() },
}));
vi.mock("@/lib/socket", () => ({ openSocket: vi.fn() }));

/** The microphone and the loudspeaker. It only remembers what it was asked to do. */
class FakeAudio {
  static last: FakeAudio;
  static microphone: () => Promise<void> = async () => undefined;
  did: string[] = [];
  microphoneLevel = 0;
  voiceLevel = 0;

  constructor(readonly listener: AudioListener) {
    FakeAudio.last = this;
  }
  private note = (what: string) => void this.did.push(what);
  ready = async () => undefined;
  connectMicrophone = async (device: string | null) => {
    this.note(`microphone ${device}`);
    await FakeAudio.microphone();
  };
  open = () => this.note("open");
  close = async () => this.note("close");
  cue = (kind: string) => this.note(`cue ${kind}`);
  play = (turn: number, sentence: number, pcm: ArrayBuffer) =>
    this.note(`play ${turn}/${sentence} ${pcm.byteLength}`);
  leaveGap = (turn: number, sentence: number) => this.note(`gap ${turn}/${sentence}`);
  endTurn = (turn: number) => this.note(`end ${turn}`);
  goOn = () => this.note("go on");
  pause = () => this.note("pause");
  resume = () => this.note("resume");
  clear = () => this.note("clear");
  resumeContext = () => undefined;
  end = () => this.note("over");
}

vi.mock("@/lib/voice-audio", async (original) => ({
  ...(await original<typeof import("@/lib/voice-audio")>()),
  VoiceAudio: class {
    constructor(listener: AudioListener) {
      return new FakeAudio(listener);
    }
  },
}));

class FakeSocket {
  readyState: number = WebSocket.CONNECTING;
  binaryType = "";
  sent: (VoiceCommand | ArrayBuffer)[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;

  send = (data: string | ArrayBuffer) => {
    expect(this.readyState, "nothing can be sent before the connection is there").toBe(WebSocket.OPEN);
    this.sent.push(typeof data === "string" ? (JSON.parse(data) as VoiceCommand) : data);
  };
  close = () => this.break(1000);

  open() {
    this.readyState = WebSocket.OPEN;
    this.onopen?.();
  }
  say(...events: VoiceEvent[]) {
    for (const event of events) this.onmessage?.({ data: JSON.stringify(event) });
  }
  sound(turn: number, sentence: number, bytes = 480) {
    const data = new ArrayBuffer(4 + bytes);
    new DataView(data).setUint16(0, turn, true);
    new DataView(data).setUint16(2, sentence, true);
    this.onmessage?.({ data });
  }
  break(code = 1006) {
    this.readyState = WebSocket.CLOSED;
    this.onclose?.({ code });
  }
}

const HOLD: VoicePreferences = { mode: "push_to_talk", hasCues: false, microphone: null };
const TALK: VoicePreferences = { ...HOLD, mode: "continuous" };
const READY: VoiceEvent = { type: "ready", conversation_id: null, stt: "server", tts: "server" };

let voice: Voice;
let sockets: FakeSocket[];
const runs = { hear: vi.fn(), hearNoMore: vi.fn() };

const pass = (milliseconds = 0) => vi.advanceTimersByTimeAsync(milliseconds);
const socket = () => sockets.at(-1)!;
const view = () => voice.get()!;
const said = () => socket().sent.filter((one): one is VoiceCommand => !(one instanceof ArrayBuffer));
const types = () => said().map((command) => command.type);
const did = () => FakeAudio.last.did;

beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  sockets = [];
  FakeAudio.microphone = async () => undefined;
  vi.mocked(openSocket).mockImplementation(() => {
    sockets.push(new FakeSocket());
    return socket() as unknown as WebSocket;
  });
  vi.mocked(api.POST).mockImplementation((async () => ({
    data: { ticket: "once" },
    response: new Response(null, { status: 200 }),
  })) as never);
  runs.hear.mockReturnValue(null);
  voice = new Voice(runs as unknown as AssistantRuns);
});

afterEach(() => {
  voice.end();
  vi.useRealTimers();
});

/** A conversation that has begun. */
async function talk(preferences = HOLD, conversationId: string | null = null) {
  await voice.start(conversationId, preferences);
  socket().open();
  socket().say(READY);
  await pass();
  expect(view().phase).toBe("live");
}

// --- What is written ------------------------------------------------------------

describe("what is written or decided without a connection", () => {
  it("waits, and goes out right after the greeting", async () => {
    await voice.start("c1", HOLD);
    voice.write("The printer is broken");
    expect(view()).toMatchObject({ phase: "connecting", question: "The printer is broken" });
    socket().open();
    expect(said()).toMatchObject([
      { type: "start", conversation_id: "c1", mode: "push_to_talk" },
      { type: "text", text: "The printer is broken" },
    ]);
    socket().break();
    await pass(300);
    socket().open();
    expect(types()).toEqual(["start"]);
  });

  it("keeps its order, and of several clicks the last one counts", async () => {
    await talk();
    socket().break();
    voice.decide("a", true);
    voice.write("One more thing");
    voice.decide("b", true);
    voice.decide("a", false);
    await pass(300);
    socket().open();
    expect(said().slice(1)).toEqual([
      { type: "text", text: "One more thing" },
      { type: "decision", call_id: "b", approved: true },
      { type: "decision", call_id: "a", approved: false },
    ]);
  });

  it("is shown again when it could never be sent", async () => {
    vi.mocked(api.POST).mockRejectedValue(new ApiError(0, "offline", "The server can't be reached."));
    await voice.start(null, HOLD);
    expect(view().phase).toBe("ended");

    vi.mocked(api.POST).mockResolvedValueOnce({
      data: { ticket: "once" },
      response: new Response(null, { status: 200 }),
    } as never);
    await voice.start(null, HOLD);
    voice.write("The printer is broken");
    socket().break();
    await pass(20_000);
    expect(view().phase).toBe("ended");
    expect(view().problem?.message).toBe(
      "The connection to the server was lost. Not sent: “The printer is broken”",
    );
  });

  it("never goes out in another conversation", async () => {
    await voice.start("c1", HOLD);
    voice.write("Only meant for the first one");
    vi.mocked(api.POST).mockRejectedValueOnce(new ApiError(403, "forbidden", "Not allowed."));
    socket().break();
    await pass(300);
    expect(view().problem?.message).toBe("Not allowed. Not sent: “Only meant for the first one”");
    await voice.start("c2", HOLD);
    socket().open();
    expect(said()).toMatchObject([{ type: "start", conversation_id: "c2" }]);
  });

  it("does not haunt the next conversation", async () => {
    await voice.start(null, TALK);
    voice.write("The printer is broken");
    socket().open();
    socket().say(READY, { type: "goodbye", reason: "idle" });
    const first = view().problem!.message;
    await voice.start(null, TALK);
    socket().open();
    expect(types()).toEqual(["start"]);
    socket().say(READY, { type: "goodbye", reason: "idle" });
    expect(view().problem!.message).toBe(first);
    expect(first).not.toContain("Not sent");
  });
});

// --- The key --------------------------------------------------------------------

describe("the key", () => {
  it("is held while somebody speaks", async () => {
    await talk();
    expect(did()).not.toContain("open");
    voice.press();
    expect(isMicrophoneOpen(view())).toBe(true);
    await pass(1_000);
    voice.release();
    // The last syllable is still part of it.
    expect(did().at(-1)).toBe("open");
    await pass(249);
    expect(types()).toEqual(["start", "talk"]);
    await pass(1);
    expect(did().at(-1)).toBe("close");
    expect(said().slice(1)).toEqual([
      { type: "talk", action: "start" },
      { type: "talk", action: "stop" },
    ]);
  });

  it("stays on after a tap, until the next press", async () => {
    await talk();
    voice.press();
    await pass(100);
    voice.release();
    await pass(5_000);
    expect(view().isTalking).toBe(true);
    voice.press();
    await pass(50);
    voice.release();
    await pass(300);
    expect(view().isTalking).toBe(false);
    expect(types()).toEqual(["start", "talk", "talk"]);
  });

  it("is switched off by a second tap, however quick", async () => {
    await talk();
    for (let tap = 0; tap < 2; tap++) {
      voice.press();
      await pass(60);
      voice.release();
      await pass(60);
    }
    await pass(250);
    expect(view().isTalking).toBe(false);
  });

  it("let go only for a moment is still held", async () => {
    await talk();
    voice.press();
    await pass(1_000);
    voice.release();
    await pass(100);
    voice.press();
    await pass(1_000);
    expect(view().isTalking).toBe(true);
    expect(types()).toEqual(["start", "talk"]);
  });

  it("can be let go without saying anything", async () => {
    await talk();
    voice.press();
    await pass(1_000);
    voice.cancel();
    await pass(1_000);
    expect(said().slice(1)).toEqual([
      { type: "talk", action: "start" },
      { type: "talk", action: "cancel" },
    ]);
    expect(isMicrophoneOpen(view())).toBe(false);
  });

  it("does nothing without a connection, and is not down after it came back", async () => {
    await voice.start(null, HOLD);
    voice.press();
    expect(view().isTalking).toBe(false);
    socket().open();
    socket().say(READY);
    await pass();
    voice.press();
    socket().break();
    expect(view()).toMatchObject({ phase: "reconnecting", isTalking: false });
    expect(did().at(-1)).toBe("close");
    voice.release();
    await pass(1_000);
    expect(types()).toEqual([]);
  });

  it("makes the voice wait, and it goes on when nothing was said", async () => {
    await talk();
    socket().say({ type: "say", turn: 1, sentence: 0, text: "There are two.", has_audio: true });
    voice.press();
    expect(did().at(-2)).toBe("pause");
    socket().say({ type: "voice", action: "pause" });
    // What still arrives is not lost.
    socket().sound(1, 0);
    expect(did().at(-1)).toBe("play 1/0 480");
    await pass(1_000);
    voice.release();
    await pass(250);
    socket().say({ type: "nothing_heard" } as VoiceEvent, { type: "voice", action: "resume" });
    expect(did().at(-1)).toBe("resume");
    expect(did()).not.toContain("clear");
    expect(view().lines).toHaveLength(1);
  });

  it("interrupts, and the next answer can be heard", async () => {
    await talk();
    socket().say({ type: "say", turn: 1, sentence: 0, text: "There are two.", has_audio: true });
    voice.press();
    socket().say({ type: "voice", action: "pause" });
    await pass(1_000);
    voice.release();
    await pass(250);
    socket().say({ type: "transcript", text: "Which ones?" }, { type: "interrupted", turn: 1 });
    // It forgets the rest, and does not wait any longer.
    expect(did().at(-1)).toBe("clear");
    socket().sound(1, 0);
    expect(did().at(-1)).toBe("clear");
    socket().say({ type: "say", turn: 2, sentence: 0, text: "These.", has_audio: true });
    socket().sound(2, 0);
    expect(did().at(-1)).toBe("play 2/0 480");
  });

  it("does not wait after an answer that had not begun", async () => {
    await talk();
    voice.press();
    socket().say({ type: "voice", action: "pause" }, { type: "interrupted", turn: 1 });
    expect(did().at(-1)).toBe("clear");
  });

  it("does not switch off the open microphone afterwards", async () => {
    await talk();
    voice.press();
    await pass(100);
    // A tap leaves it on. With the next one somebody chooses the other mode.
    voice.release();
    await pass(1_000);
    voice.release();
    voice.setMode("continuous");
    await pass(1_000);
    expect(isMicrophoneOpen(view())).toBe(true);
    expect(did().filter((what) => what === "open" || what === "close")).toEqual(["open", "close", "open"]);
    expect(said().slice(1)).toEqual([
      { type: "talk", action: "start" },
      { type: "talk", action: "cancel" },
      { type: "mode", mode: "continuous" },
    ]);
  });
});

/** The speech recognition of a browser. It says what it has understood when it is stopped. */
class FakeRecognition {
  static last: FakeRecognition;
  onresult: ((event: object) => void) | null = null;
  onend: (() => void) | null = null;
  constructor() {
    FakeRecognition.last = this;
  }
  start = () => undefined;
  abort = vi.fn();
  stop = () => this.onend?.();
  understand(transcript: string, isFinal: boolean) {
    this.onresult?.({ resultIndex: 0, results: [{ isFinal, 0: { transcript } }] });
  }
}

describe("the key, when the browser listens by itself", () => {
  beforeEach(() => vi.stubGlobal("SpeechRecognition", FakeRecognition));
  afterEach(() => vi.unstubAllGlobals());

  async function hold(milliseconds = 1_000) {
    await voice.start(null, HOLD);
    socket().open();
    socket().say({ type: "ready", conversation_id: null, stt: "browser", tts: "server" });
    await pass();
    expect(view().ears).toBe("browser");
    voice.press();
    await pass(milliseconds);
  }

  it("sends what it understood, and the server does not wait for sound", async () => {
    await hold();
    FakeRecognition.last.understand("What is over", false);
    expect(view()).toMatchObject({ question: "What is over", isGuess: true });
    await pass(1_000);
    FakeRecognition.last.understand("What is overdue?", true);
    voice.release();
    await pass(250);
    // The first word is known half a second after it was spoken, and a "yes" only counts after its question.
    expect(said().slice(1)).toEqual([
      { type: "talk", action: "start" },
      { type: "text", text: "What is overdue?", spoken_ms: 1_750 },
      { type: "talk", action: "cancel" },
    ]);
    expect(view()).toMatchObject({ isTalking: false, isGuess: false });
  });

  it("lets the server wait until it is clear what was said", async () => {
    await hold();
    const recognition = FakeRecognition.last;
    recognition.stop = () => undefined;
    recognition.understand("What is over", false);
    voice.release();
    await pass(1_000);
    expect(types()).toEqual(["start", "talk"]);
    recognition.understand("What is overdue?", true);
    recognition.onend?.();
    expect(types()).toEqual(["start", "talk", "text", "talk"]);
  });

  it("does not wait for ever", async () => {
    await hold();
    const recognition = FakeRecognition.last;
    recognition.stop = () => undefined;
    recognition.understand("What is overdue?", true);
    voice.release();
    await pass(6_000);
    expect(types()).toEqual(["start", "talk", "text", "talk"]);
    expect(recognition.abort).toHaveBeenCalled();
    recognition.onend?.();
    expect(types()).toHaveLength(4);
  });

  it("goes on listening after the other mode was chosen in the middle", async () => {
    await hold();
    const before = FakeRecognition.last;
    voice.setMode("continuous");
    expect(before.abort).toHaveBeenCalled();
    expect(FakeRecognition.last).not.toBe(before);
    FakeRecognition.last.onend?.();
    FakeRecognition.last.understand("What is overdue?", true);
    expect(said().at(-1)).toMatchObject({ type: "text", text: "What is overdue?" });
    voice.setMode("push_to_talk");
    expect(view().notice).toBeNull();
  });

  it("knows how old it is when it had to wait for the connection", async () => {
    await hold();
    socket().break();
    voice.write("Yes", performance.now() - 200);
    voice.write("Typed");
    await pass(300);
    socket().open();
    expect(said().slice(1)).toEqual([
      { type: "text", text: "Yes", spoken_ms: 500 },
      { type: "text", text: "Typed" },
    ]);
  });

  it("says so when it understood nothing, and is ready again", async () => {
    await hold();
    socket().say({ type: "state", state: "hearing" });
    voice.release();
    await pass(250);
    expect(said().at(-1)).toEqual({ type: "talk", action: "cancel" });
    expect(view().notice).toMatch(/did not hear anything/);
  });
});

describe("the microphone", () => {
  const live = { phase: "live", state: "listening", ears: "server", reading: null } as VoiceView;

  test.each<[string, Partial<VoiceView>, boolean]>([
    ["the key is up", { mode: "push_to_talk", isTalking: false }, false],
    ["the key is down", { mode: "push_to_talk", isTalking: true }, true],
    ["talking freely", { mode: "continuous" }, true],
    // Our own voice is recognized and left out by the browser, so people can interrupt.
    [
      "talking freely while the assistant speaks",
      { mode: "continuous", state: "speaking", reading: 0 },
      true,
    ],
    ["it is muted", { mode: "continuous", isMuted: true }, false],
    ["connecting", { mode: "continuous", phase: "connecting" }, false],
    ["reconnecting", { mode: "continuous", phase: "reconnecting" }, false],
    ["it has ended", { mode: "push_to_talk", isTalking: true, phase: "ended" }, false],
    // The browser does not tell voices apart: it must not listen to the assistant.
    ["the browser listens", { mode: "continuous", ears: "browser" }, true],
    ["the browser listens and speaks", { mode: "continuous", ears: "browser", state: "speaking" }, false],
    ["the browser still reads", { mode: "continuous", ears: "browser", reading: 2 }, false],
    ["nobody can listen", { mode: "push_to_talk", isTalking: true, ears: "none" }, false],
  ])("when %s", (_, change, expected) => {
    expect(isMicrophoneOpen({ ...live, ...change })).toBe(expected);
  });

  it("stays muted when the connection comes back", async () => {
    await talk(TALK);
    voice.toggleMute();
    expect(did().at(-1)).toBe("close");
    socket().break();
    await pass(300);
    socket().open();
    socket().say(READY);
    await pass();
    expect(said().at(-1)).toEqual({ type: "mute", muted: true });
    expect(isMicrophoneOpen(view())).toBe(false);
  });

  it("explains what is wrong when it may not be used", async () => {
    FakeAudio.microphone = async () => {
      throw new VoiceProblem("The microphone is blocked", "Allow it for this page.");
    };
    await voice.start(null, HOLD);
    socket().open();
    socket().say(READY);
    await pass(300);
    expect(view()).toMatchObject({ phase: "ended", problem: { title: "The microphone is blocked" } });
    expect(did().at(-1)).toBe("over");
    expect(socket().readyState).toBe(WebSocket.CLOSED);
  });

  it("is switched off when somebody hangs up while it is still being asked for", async () => {
    let allow = () => undefined as void;
    FakeAudio.microphone = () => new Promise<void>((resolve) => (allow = resolve));
    await voice.start(null, TALK);
    socket().open();
    socket().say(READY);
    await pass();
    voice.end();
    allow();
    await pass(300);
    expect(voice.get()).toBeNull();
    expect(did()).not.toContain("open");
    expect(did().at(-1)).toBe("over");
  });
});

// --- The answer -----------------------------------------------------------------

describe("an answer", () => {
  const sentence = (number: number, text: string, turn = 1): VoiceEvent => ({
    type: "say",
    turn,
    sentence: number,
    text,
    has_audio: true,
  });
  const shown = () => view().lines.map(({ text }) => text);

  beforeEach(() => talk(TALK));

  it("is shown and played, and the server hears how far it got", () => {
    socket().say(
      { type: "transcript", text: "What is overdue?" },
      sentence(0, "Two tasks."),
      sentence(1, "Both late."),
    );
    socket().sound(1, 0);
    FakeAudio.last.listener.onStarted(1, 0);
    expect(view()).toMatchObject({ question: "What is overdue?", reading: 0 });
    socket().say({ type: "say.end", turn: 1 });
    FakeAudio.last.listener.onStarted(1, 1);
    FakeAudio.last.listener.onDone(1);
    expect(view().reading).toBeNull();
    expect(did().slice(-2)).toEqual(["play 1/0 480", "end 1"]);
    expect(said().slice(1)).toEqual([
      { type: "playback", turn: 1, sentence: 0, state: "started" },
      { type: "playback", turn: 1, sentence: 1, state: "started" },
      { type: "playback", turn: 1, sentence: 1, state: "done" },
    ]);
  });

  it("that is interrupted ends where it was heard last", () => {
    socket().say(sentence(0, "One."), sentence(1, "Two."), sentence(2, "Three."));
    FakeAudio.last.listener.onStarted(1, 1);
    socket().say({ type: "interrupted", turn: 1 });
    expect(shown()).toEqual(["One.", "Two."]);
    expect(did().at(-1)).toBe("clear");
    // Whatever still arrives of it is too late.
    socket().sound(1, 2);
    FakeAudio.last.listener.onStarted(1, 2);
    expect(did().at(-1)).toBe("clear");
    expect(view().reading).toBeNull();
  });

  it("does not mix with the one before", () => {
    socket().say(sentence(0, "Old."), sentence(0, "New.", 2));
    socket().sound(1, 0);
    socket().sound(2, 0);
    expect(shown()).toEqual(["New."]);
    expect(did().filter((what) => what.startsWith("play"))).toEqual(["play 2/0 480"]);
  });

  it("without audio is read out by the browser, in its place", async () => {
    socket().say({ ...sentence(0, "Two tasks."), has_audio: false } as VoiceEvent);
    expect(did().at(-1)).toBe("gap 1/0");
    // jsdom has no voice of its own: the sentence is shown, and the rest goes on.
    FakeAudio.last.listener.onGap(1, 0);
    await pass();
    expect(view().reading).toBe(0);
    expect(did().at(-1)).toBe("go on");
  });

  it("tells the page which conversation it belongs to", () => {
    runs.hear.mockReturnValue("c1");
    socket().say({ type: "run.started", conversation: conversation() });
    expect(runs.hear).toHaveBeenLastCalledWith(
      { event: "run.started", data: { conversation: conversation() } },
      expect.any(Function),
    );
    expect(view().conversationId).toBe("c1");
  });
});

// --- The connection -------------------------------------------------------------

describe("a lost connection", () => {
  it("is made again, for the same conversation and by the same name", async () => {
    await talk(TALK, "c1");
    const [first] = said();
    for (const pause of [300, 1_000, 2_000]) {
      const before = sockets.length;
      socket().break();
      await pass(pause - 1);
      expect(sockets).toHaveLength(before);
      await pass(1);
      expect(sockets).toHaveLength(before + 1);
    }
    socket().open();
    expect(said()).toEqual([first]);
    socket().say(READY);
    await pass();
    expect(view()).toMatchObject({ phase: "live", conversationId: "c1" });
    // It worked, so the next pause is a short one again.
    socket().break();
    await pass(300);
    expect(sockets).toHaveLength(5);
  });

  it("is given up some time", async () => {
    await talk(TALK);
    for (let tries = 0; tries < 10; tries++) {
      socket().break();
      await pass(8_000);
    }
    expect(sockets).toHaveLength(6);
    expect(view().problem?.title).toBe("The conversation was cut off");
  });

  it("is not made again when another tab is talking", async () => {
    await voice.start(null, TALK);
    socket().open();
    socket().say({
      type: "error",
      code: "busy",
      message: "You are talking in another window.",
      retryable: false,
    });
    socket().break(4409);
    await pass(10_000);
    expect(sockets).toHaveLength(1);
    expect(view().problem).toMatchObject({
      title: "You are talking already",
      message: "You are talking in another window.",
    });
  });

  it("means nothing after hanging up", async () => {
    await talk(TALK);
    voice.end();
    await pass(20_000);
    expect(sockets).toHaveLength(1);
    expect(voice.get()).toBeNull();
    expect(runs.hearNoMore).toHaveBeenCalled();
  });

  it("that never comes about is noticed", async () => {
    await voice.start(null, TALK);
    await pass(10_000);
    expect(view().phase).toBe("connecting");
    expect(sockets.length).toBeGreaterThan(0);
    await pass(120_000);
    expect(view()).toMatchObject({ phase: "ended", problem: { title: "The conversation was cut off" } });
  });
});
