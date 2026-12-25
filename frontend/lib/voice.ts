import { api, ApiError, messageOf, unwrap } from "@/lib/api-client";
import type { AssistantRuns } from "@/lib/assistant";
import { openSocket } from "@/lib/socket";
import { spoken, type Plain } from "@/lib/speak";
import { Store } from "@/lib/store";
import { randomId } from "@/lib/utils";
import { VoiceAudio, VoiceProblem } from "@/lib/voice-audio";
import { BrowserEars, BrowserVoice, canBrowserListen } from "@/lib/voice-browser";
import type { AgentEvent, VoiceCommand, VoiceEvent, VoiceMode, VoiceState } from "@/types";

export type Line = { turn: number; sentence: number; text: string };

/** `began`: when the first word was spoken, by `performance.now()`. Left out if it was typed. */
type WrittenText = Extract<VoiceCommand, { type: "text" }> & { began?: number };
type Decision = Extract<VoiceCommand, { type: "decision" }>;

/** What there is to see of a voice conversation. */
export type VoiceView = {
  phase: "connecting" | "live" | "reconnecting" | "ended";
  /** What the server is doing. `shownState` also knows what the browser is doing. */
  state: VoiceState;
  mode: VoiceMode;
  isMuted: boolean;
  /** The push-to-talk key is down. */
  isTalking: boolean;
  conversationId: string | null;
  /** Who turns speech into text, and text into speech. */
  ears: "server" | "browser" | "none";
  mouth: "server" | "browser";
  /** What was understood. While the browser listens itself: what it understands so far. */
  question: string;
  isGuess: boolean;
  /** The answer, sentence by sentence, as it is read out. */
  lines: Line[];
  /** The number of the sentence that can be heard right now. */
  reading: number | null;
  notice: string | null;
  /** Why it has ended, if nobody hung up. */
  problem: VoiceProblem | null;
};

export type VoicePreferences = {
  mode: VoiceMode;
  hasCues: boolean;
  microphone: string | null;
};

/** People let go of the key while they still speak the last syllable. */
const TAIL_MS = 250;
/** Somebody who lets go of the key this soon did not want to hold it: it stays on until the next press. */
const TAP_MS = 350;
const RECONNECT_PAUSES_MS = [300, 1_000, 2_000, 4_000, 8_000];
const PATIENCE_MS = 10_000;
/** While the browser listens itself, it must not hear the assistant. */
const QUIET_STATES: VoiceState[] = ["idle", "listening", "hearing", "awaiting_approval"];

const FRESH: VoiceView = {
  phase: "connecting",
  state: "idle",
  mode: "push_to_talk",
  isMuted: false,
  isTalking: false,
  conversationId: null,
  ears: "server",
  mouth: "server",
  question: "",
  isGuess: false,
  lines: [],
  reading: null,
  notice: null,
  problem: null,
};

export type ShownState = VoiceState | "connecting";

export function shownState(view: VoiceView): ShownState {
  if (view.phase !== "live") return "connecting";
  return view.isTalking || view.isGuess ? "hearing" : view.state;
}

/** Whether anything that is said now is heard. */
export function isMicrophoneOpen(view: VoiceView): boolean {
  if (view.phase !== "live" || view.ears === "none") return false;
  if (view.mode === "push_to_talk") return view.isTalking;
  if (view.isMuted) return false;
  return view.ears === "server" || (QUIET_STATES.includes(view.state) && view.reading === null);
}

/**
 * The voice conversation of this browser tab. Like the runs of the assistant it lives above
 * the pages, so it goes on while the person looks at a task that was mentioned.
 *
 * What the assistant does and writes is passed on to `runs`, and appears in the chat as well.
 * Only what belongs to speaking stays here.
 */
export class Voice extends Store {
  private view: VoiceView | null = null;
  private preferences: VoicePreferences = { mode: "push_to_talk", hasCues: true, microphone: null };
  private audio: VoiceAudio | null = null;
  private socket: WebSocket | null = null;
  private wakeLock: WakeLockSentinel | null = null;
  /** Counts the conversations. Whatever still arrives for an older one is dropped. */
  private session = 0;
  /** By this name the server knows us again when the connection was lost. */
  private line = "";
  private failures = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  /** The answer that is being read out. Audio of any other one is too late. */
  private turn: number | null = null;
  private isListening = false;
  /** What was written or decided while there was no connection. It goes out as soon as there is one. */
  private unsent: (WrittenText | Decision)[] = [];
  private pressedAt = 0;
  private letGo: ReturnType<typeof setTimeout> | undefined;

  private reader = new BrowserVoice();
  private ears = new BrowserEars({
    onGuess: (text) => text && this.change({ question: text, isGuess: true, lines: [], notice: null }),
    onText: (text, began) => {
      this.change({ isGuess: false });
      if (text) this.write(text, began);
      if (this.view?.mode !== "push_to_talk") return;
      if (!text) this.change({ notice: spoken()(NOTHING_HEARD) });
      // Now it is clear what was said, and the server does not have to wait any more.
      if (!this.view.isTalking) this.send({ type: "talk", action: "cancel" });
    },
    onProblem: (reason) => this.fail(VoiceProblem.of(...EARS_PROBLEMS[reason])),
  });

  constructor(private runs: AssistantRuns) {
    super();
  }

  get = () => this.view;

  /** How loud it is right now, on the side that speaks. */
  level = (): number =>
    (this.view?.state === "speaking" && !this.view.isTalking
      ? this.audio?.voiceLevel
      : this.audio?.microphoneLevel) ?? 0;

  microphoneLevel = (): number => this.audio?.microphoneLevel ?? 0;

  isOn = (): boolean => this.view !== null && this.view.phase !== "ended";

  // --- Beginning and end ---------------------------------------------------------

  /** Has to be called from a click or a key press, or the browser stays silent. */
  async start(conversationId: string | null, preferences: VoicePreferences) {
    if (this.isOn()) return;
    const session = ++this.session;
    this.line = randomId();
    this.preferences = preferences;
    this.failures = 0;
    this.unsent = [];
    this.view = { ...FRESH, conversationId, mode: preferences.mode };
    this.tell();
    try {
      this.audio = new VoiceAudio({
        onHeard: (pcm) => this.socket?.readyState === WebSocket.OPEN && this.socket.send(pcm),
        onStarted: this.started,
        onGap: (turn, sentence) => void this.readOut(turn, sentence),
        onDone: this.done,
        onMicrophoneLost: () => void this.connectMicrophone(null),
      });
      await this.audio.ready();
      if (session === this.session) await this.connect();
    } catch (error) {
      if (session === this.session) this.fail(error);
    }
  }

  /** Hangs up. */
  end = () => {
    if (!this.view) return;
    if (this.preferences.hasCues && this.isOn()) this.audio?.cue("down");
    this.cleanUp();
    this.view = null;
    this.tell();
  };

  private fail(error: unknown) {
    if (!this.view) return;
    let problem =
      error instanceof VoiceProblem
        ? error
        : new VoiceProblem(spoken()("The conversation has ended"), messageOf(error));
    // Nobody should find out later that something they wrote has never arrived.
    const lost = this.unsent.find((command) => command.type === "text");
    if (lost)
      problem = new VoiceProblem(
        problem.title,
        `${problem.message} ${spoken()("Not sent: “{text}”", { text: lost.text })}`,
      );
    this.cleanUp();
    this.view = { ...this.view, phase: "ended", isTalking: false, isGuess: false, reading: null, problem };
    this.tell();
  }

  private cleanUp() {
    this.session++;
    clearTimeout(this.timer);
    clearTimeout(this.letGo);
    this.closeSocket();
    this.ears.close();
    this.reader.stop();
    // The last tone may still be heard.
    const audio = this.audio;
    void audio?.close();
    setTimeout(() => audio?.end(), 250);
    this.audio = null;
    this.turn = null;
    this.isListening = false;
    void this.wakeLock?.release().catch(() => undefined);
    this.wakeLock = null;
    document.removeEventListener("visibilitychange", this.stayAwake);
    this.runs.hearNoMore();
  }

  private closeSocket() {
    const socket = this.socket;
    this.socket = null;
    if (!socket) return;
    socket.onmessage = socket.onclose = null;
    socket.close(1000);
  }

  /** A phone must not fall asleep while somebody talks to it. */
  private stayAwake = () => {
    if (document.visibilityState !== "visible" || !("wakeLock" in navigator)) return;
    navigator.wakeLock.request("screen").then(
      (lock) => {
        if (this.isOn()) this.wakeLock = lock;
        else void lock.release();
      },
      () => undefined,
    );
  };

  // --- The connection ------------------------------------------------------------

  private async connect() {
    const session = this.session;
    const { ticket } = await unwrap(api.POST("/api/v1/voice/ticket"));
    if (session !== this.session || !this.view) return;
    const socket = openSocket("/api/v1/voice/ws", ticket);
    socket.binaryType = "arraybuffer";
    this.socket = socket;
    this.timer = setTimeout(() => socket.close(), PATIENCE_MS);
    socket.onopen = () => {
      this.send({
        type: "start",
        mode: this.view?.mode ?? "push_to_talk",
        conversation_id: this.view?.conversationId ?? null,
        line: this.line,
      });
      for (const command of this.unsent.splice(0))
        this.send(command.type === "text" ? withAge(command) : command);
    };
    socket.onmessage = ({ data }: MessageEvent<string | ArrayBuffer>) => {
      if (typeof data === "string") this.receive(JSON.parse(data));
      else this.receiveAudio(data);
    };
    socket.onclose = ({ code }) => this.lost(code);
  }

  /** The connection is gone, although nobody hung up. */
  private lost(code: number) {
    clearTimeout(this.timer);
    this.socket = null;
    if (!this.view || this.view.phase === "ended") return;
    // 4409: another tab is talking already. The server has said so in words, before it closed the connection.
    const pause = RECONNECT_PAUSES_MS[this.failures++];
    if (code === 4409 || pause === undefined) {
      const t = spoken();
      const why = code === 4409 && this.view.notice;
      this.fail(
        new VoiceProblem(
          code === 4409 ? t("You are talking already") : t("The conversation was cut off"),
          why || t("The connection to the server was lost."),
        ),
      );
      return;
    }
    this.hush();
    this.runs.hearNoMore();
    this.change({ phase: this.view.phase === "live" ? "reconnecting" : this.view.phase, isTalking: false });
    const session = this.session;
    this.timer = setTimeout(() => {
      this.connect().catch((error: unknown) => {
        if (session !== this.session) return;
        const isTemporary = error instanceof ApiError && (error.status === 0 || error.status >= 500);
        if (isTemporary) this.lost(1006);
        else this.fail(error);
      });
    }, pause);
  }

  /** Says whether it went out. Most of what is said here means nothing anymore after a moment without connection. */
  private send(command: VoiceCommand): boolean {
    if (this.socket?.readyState !== WebSocket.OPEN) return false;
    this.socket.send(JSON.stringify(command));
    return true;
  }

  private receive(message: VoiceEvent) {
    switch (message.type) {
      case "ready":
        void this.begin(message);
        break;
      case "state":
        this.change({ state: message.state });
        break;
      case "transcript":
        this.change({ question: message.text, isGuess: false, lines: [], notice: null });
        break;
      case "nothing_heard":
        this.change({ notice: spoken()(NOTHING_HEARD) });
        break;
      case "say":
        this.say(message);
        break;
      case "say.end":
        if (message.turn === this.turn) this.audio?.endTurn(message.turn);
        break;
      case "interrupted":
        this.runs.hearNoMore();
        this.hush();
        break;
      case "voice":
        if (message.action === "pause") this.wait();
        else {
          this.audio?.resume();
          this.reader.resume();
        }
        break;
      case "goodbye":
        if (message.reason === "idle") this.fail(VoiceProblem.of(...NOBODY_THERE));
        else this.end();
        break;
      default: {
        if (message.type === "error") this.change({ notice: message.message });
        const { type: event, ...data } = message;
        const id = this.runs.hear({ event, data } as AgentEvent, this.interrupt);
        if (id && id !== this.view?.conversationId) this.change({ conversationId: id });
      }
    }
  }

  private async begin({ conversation_id, stt, tts }: Extract<VoiceEvent, { type: "ready" }>) {
    clearTimeout(this.timer);
    if (!this.view) return;
    const isFirst = this.view.phase === "connecting";
    this.failures = 0;
    const ears = stt === "server" ? "server" : canBrowserListen() ? "browser" : "none";
    if (ears === "server" && isFirst && !(await this.connectMicrophone(this.preferences.microphone))) return;
    if (this.view.isMuted) this.send({ type: "mute", muted: true });
    this.change({
      phase: "live",
      ears,
      mouth: tts,
      conversationId: conversation_id ?? this.view.conversationId,
    });
    if (!isFirst) return;
    this.stayAwake();
    document.addEventListener("visibilitychange", this.stayAwake);
    if (this.preferences.hasCues && this.view.mode === "continuous") this.audio?.cue("up");
  }

  private async connectMicrophone(deviceId: string | null): Promise<boolean> {
    const session = this.session;
    try {
      await this.audio?.connectMicrophone(deviceId);
      return session === this.session;
    } catch (error) {
      if (session === this.session) this.fail(error);
      return false;
    }
  }

  // --- What the person does ------------------------------------------------------

  /** The push-to-talk key goes down. */
  press = () => {
    const { view } = this;
    if (view?.phase !== "live" || view.mode !== "push_to_talk" || view.ears === "none") return;
    this.audio?.resumeContext();
    if (view.isTalking) {
      // It was only let go for a moment, or it has been left on with a tap.
      clearTimeout(this.letGo);
      this.letGo = undefined;
      return;
    }
    this.pressedAt = performance.now();
    this.wait();
    this.send({ type: "talk", action: "start" });
    if (this.preferences.hasCues) this.audio?.cue("up");
    this.change({ isTalking: true, notice: null });
  };

  /** The key goes up. After a short tap it stays on, for people who do not want to hold it, or cannot. */
  release = () => {
    if (!this.view?.isTalking || this.letGo) return;
    const isTap = performance.now() - this.pressedAt < TAP_MS;
    if (isTap) {
      this.pressedAt = -Infinity;
      return;
    }
    const session = this.session;
    this.letGo = setTimeout(async () => {
      this.letGo = undefined;
      // What the browser itself understands comes as text, and that takes a moment.
      const isUnderstanding = this.ears.isOpen;
      const passedOn = this.audio?.close();
      this.change({ isTalking: false });
      await passedOn;
      if (session !== this.session) return;
      if (!isUnderstanding)
        this.send({ type: "talk", action: this.view?.ears === "browser" ? "cancel" : "stop" });
      if (this.preferences.hasCues) this.audio?.cue("down");
    }, TAIL_MS);
  };

  /** Forgets what is being said. */
  cancel = () => {
    if (!this.view?.isTalking) return;
    clearTimeout(this.letGo);
    this.letGo = undefined;
    this.closeEars();
    this.change({ isTalking: false, isGuess: false, question: "" });
    this.send({ type: "talk", action: "cancel" });
  };

  /** Without waiting for what they have understood. */
  private closeEars() {
    if (this.view?.ears !== "browser") return;
    this.ears.close();
    this.isListening = false;
  }

  toggleMute = () => {
    const { view } = this;
    if (view?.phase !== "live" || view.mode !== "continuous") return;
    this.audio?.resumeContext();
    this.send({ type: "mute", muted: !view.isMuted });
    if (this.preferences.hasCues) this.audio?.cue(view.isMuted ? "up" : "down");
    this.change({ isMuted: !view.isMuted });
  };

  setMode(mode: VoiceMode) {
    if (!this.view || this.view.mode === mode) return;
    this.preferences = { ...this.preferences, mode };
    this.cancel();
    this.closeEars();
    this.send({ type: "mode", mode });
    if (this.view.isMuted) this.send({ type: "mute", muted: false });
    this.change({ mode, isTalking: false, isMuted: false, isGuess: false });
  }

  setCues(hasCues: boolean) {
    this.preferences = { ...this.preferences, hasCues };
  }

  setMicrophone(deviceId: string | null) {
    this.preferences = { ...this.preferences, microphone: deviceId };
    if (this.isOn() && this.view?.ears === "server") void this.connectMicrophone(deviceId);
  }

  write(text: string, began?: number) {
    this.audio?.resumeContext();
    const command: WrittenText = { type: "text", text, began };
    if (this.send(withAge(command))) return;
    this.unsent.push(command);
    this.change({ question: text, isGuess: false, lines: [], notice: null });
  }

  decide(callId: string, approved: boolean) {
    this.audio?.resumeContext();
    const command: Decision = { type: "decision", call_id: callId, approved };
    if (this.send(command)) return;
    // The last click counts.
    this.unsent = this.unsent.filter((other) => other.type === "text" || other.call_id !== callId);
    this.unsent.push(command);
  }

  /** Be quiet, and stop working. */
  interrupt = () => {
    this.hush();
    this.send({ type: "interrupt" });
  };

  // --- Reading out ---------------------------------------------------------------

  private say({ turn, sentence, text, has_audio }: Extract<VoiceEvent, { type: "say" }>) {
    const lines = turn === this.turn ? (this.view?.lines ?? []) : [];
    this.turn = turn;
    // The same sentence comes a second time when it turned out that there is no audio for it.
    if (!lines.some((line) => line.sentence === sentence))
      this.change({ lines: [...lines, { turn, sentence, text }] });
    if (!has_audio) this.audio?.leaveGap(turn, sentence);
  }

  private receiveAudio(data: ArrayBuffer) {
    const header = new DataView(data);
    const [turn, sentence] = [header.getUint16(0, true), header.getUint16(2, true)];
    if (turn === this.turn) this.audio?.play(turn, sentence, data.slice(4));
  }

  private started = (turn: number, sentence: number) => {
    if (turn !== this.turn) return;
    this.send({ type: "playback", turn, sentence, state: "started" });
    this.change({ reading: sentence });
  };

  private async readOut(turn: number, sentence: number) {
    const line = this.view?.lines.find((one) => one.turn === turn && one.sentence === sentence);
    if (line && turn === this.turn) await this.reader.read(line.text, () => this.started(turn, sentence));
    if (turn === this.turn) this.audio?.goOn();
  }

  private done = (turn: number) => {
    if (turn !== this.turn) return;
    this.send({ type: "playback", turn, sentence: this.view?.reading ?? 0, state: "done" });
    this.change({ reading: null });
  };

  /** Quiet at once. When the server knows what was said, it says whether the voice goes on, or is over. */
  private wait() {
    this.audio?.pause();
    this.reader.pause();
  }

  /** It is over. What was not read out disappears from the screen too: it was never said. */
  private hush() {
    this.turn = null;
    this.audio?.clear();
    this.reader.stop();
    const { reading, lines } = this.view ?? FRESH;
    if (reading === null) return;
    this.change({ reading: null, lines: lines.filter((line) => line.sentence <= reading) });
  }

  // --- State ---------------------------------------------------------------------

  private change(change: Partial<VoiceView>) {
    if (!this.view) return;
    this.view = { ...this.view, ...change };
    this.listenOrNot(this.view);
    this.tell();
  }

  /** Opens and closes the microphone. What decides about it is only in `isMicrophoneOpen`. */
  private listenOrNot(view: VoiceView) {
    const should = isMicrophoneOpen(view);
    if (should === this.isListening) return;
    this.isListening = should;
    if (view.ears === "browser") {
      if (should) this.ears.open(view.mode === "continuous");
      else if (view.mode === "push_to_talk") this.ears.finish();
      else this.ears.close();
    } else if (should) this.audio?.open();
    else void this.audio?.close();
  }
}

/** The server wants to know whether a "yes" was spoken before its question. It only knows its own clock. */
function withAge({ began, ...command }: WrittenText): VoiceCommand {
  if (began === undefined) return command;
  return { ...command, spoken_ms: Math.min(Math.round(performance.now() - began), 600_000) };
}

const NOTHING_HEARD: Plain = "I did not hear anything. Please try again.";

/** What has happened, and what to do now. */
type Words = [title: Plain, message: Plain];

const NOBODY_THERE: Words = [
  "The conversation has ended",
  "Nobody had said anything for a while, so the microphone was switched off.",
];

const EARS_PROBLEMS: Record<"blocked" | "no-microphone" | "unreachable", Words> = {
  blocked: [
    "The microphone is blocked",
    "Allow it for this page: click the icon to the left of the address, switch the microphone on, and try again.",
  ],
  "no-microphone": ["No microphone was found", "Connect one, and try again."],
  unreachable: [
    "Speech could not be recognized",
    "Your browser uses a service on the internet for that, and it does not answer. You can write in the chat instead.",
  ],
};
