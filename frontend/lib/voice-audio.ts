import { spoken, type Plain } from "@/lib/speak";

/** Where the two audio processors come from, see there. */
const WORKLET = "/worklets/voice.js";

/** Something that keeps a voice conversation from working, in words that help. */
export class VoiceProblem extends Error {
  constructor(
    readonly title: string,
    message: string,
  ) {
    super(message);
    this.name = "VoiceProblem";
  }

  /** One of our own, in the language that the page has at this moment. */
  static of(title: Plain, message: Plain) {
    const t = spoken();
    return new VoiceProblem(t(title), t(message));
  }
}

export type AudioListener = {
  /** What the microphone hears: 16-bit audio with 16,000 samples per second. */
  onHeard: (pcm: ArrayBuffer) => void;
  /** This sentence can be heard from now on. */
  onStarted: (turn: number, sentence: number) => void;
  /** Everything before this sentence has been played, and there is no audio for it. */
  onGap: (turn: number, sentence: number) => void;
  /** Everything of this turn has been played. */
  onDone: (turn: number) => void;
  /** The microphone is gone, for example because it was unplugged. */
  onMicrophoneLost: () => void;
};

type MicrophoneNews =
  { type: "pcm"; pcm: ArrayBuffer } | { type: "closed" } | { type: "level"; level: number };
type SpeakerNews =
  | { type: "started" | "gap"; turn: number; sentence: number }
  | { type: "done"; turn: number }
  | { type: "level"; level: number };

/** The microphone and the loudspeaker of one voice conversation. */
export class VoiceAudio {
  /** How loud it is, from 0 to 1. Read once per frame, so nothing needs to be told about it. */
  microphoneLevel = 0;
  voiceLevel = 0;

  private context: AudioContext;
  private loaded: Promise<void>;
  private speaker: AudioWorkletNode | null = null;
  private microphone: AudioWorkletNode | null = null;
  private stream: MediaStream | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private closed: (() => void)[] = [];
  private isOver = false;

  /** Has to be created while a click is being handled: otherwise browsers keep it silent. */
  constructor(private listener: AudioListener) {
    if (!window.AudioWorkletNode || !navigator.mediaDevices)
      throw VoiceProblem.of(
        window.isSecureContext ? "This browser is too old to talk" : "Talking needs a secure connection",
        window.isSecureContext
          ? "Please use a current version of Chrome, Edge, Safari or Firefox."
          : "Browsers allow the microphone only on pages that were opened with https.",
      );
    this.context = new AudioContext({ latencyHint: "interactive" });
    void this.context.resume();
    this.loaded = this.context.audioWorklet.addModule(WORKLET).then(() => {
      if (!this.isOver) this.setUpSpeaker();
    });
    // A phone call or another app can take the sound away for a while.
    document.addEventListener("visibilitychange", this.wake);
  }

  private wake = () => {
    if (document.visibilityState === "visible") this.resumeContext();
  };

  /** Some browsers put the sound to sleep. Any click may wake it up again. */
  resumeContext() {
    if (!this.isOver && this.context.state !== "running") void this.context.resume().catch(() => undefined);
  }

  // --- Loudspeaker ---------------------------------------------------------------

  private setUpSpeaker() {
    this.speaker = new AudioWorkletNode(this.context, "speaker", {
      numberOfInputs: 0,
      outputChannelCount: [2],
    });
    this.speaker.port.onmessage = ({ data }: MessageEvent<SpeakerNews>) => {
      if (data.type === "level") this.voiceLevel = loudness(data.level);
      else if (data.type === "started") this.listener.onStarted(data.turn, data.sentence);
      else if (data.type === "gap") this.listener.onGap(data.turn, data.sentence);
      else this.listener.onDone(data.turn);
    };
    this.speaker.connect(this.context.destination);
  }

  async ready() {
    await this.loaded;
  }

  play(turn: number, sentence: number, pcm: ArrayBuffer) {
    this.speaker?.port.postMessage({ type: "audio", turn, sentence, pcm }, [pcm]);
  }

  /** A sentence without audio. Nothing after it is played before `goOn`. */
  leaveGap(turn: number, sentence: number) {
    this.speaker?.port.postMessage({ type: "gap", turn, sentence });
  }

  endTurn(turn: number) {
    this.speaker?.port.postMessage({ type: "end", turn });
  }

  goOn = () => this.speaker?.port.postMessage({ type: "go" });
  pause = () => this.speaker?.port.postMessage({ type: "pause" });
  resume = () => this.speaker?.port.postMessage({ type: "resume" });
  /** Forgets everything that has not been played yet. */
  clear = () => this.speaker?.port.postMessage({ type: "clear" });

  // --- Microphone ----------------------------------------------------------------

  /** Asks for the microphone, or changes to another one. Nothing is passed on before `open`. */
  async connectMicrophone(deviceId: string | null) {
    await this.loaded;
    const stream = await requestMicrophone(deviceId);
    if (this.isOver) return stop(stream);
    stop(this.stream);
    this.source?.disconnect();
    this.stream = stream;
    for (const track of stream.getAudioTracks())
      track.onended = () => this.stream === stream && !this.isOver && this.listener.onMicrophoneLost();
    if (!this.microphone) {
      this.microphone = new AudioWorkletNode(this.context, "microphone", { numberOfOutputs: 0 });
      this.microphone.port.onmessage = ({ data }: MessageEvent<MicrophoneNews>) => {
        if (data.type === "pcm") this.listener.onHeard(data.pcm);
        else if (data.type === "level") this.microphoneLevel = loudness(data.level);
        else this.closed.splice(0).forEach((resolve) => resolve());
      };
    }
    this.source = this.context.createMediaStreamSource(stream);
    this.source.connect(this.microphone);
    this.listen(this.isOpen);
  }

  private isOpen = false;

  /** From now on, what somebody says is passed on. */
  open() {
    this.isOpen = true;
    this.listen(true);
    this.microphone?.port.postMessage({ type: "open" });
  }

  /** Resolves once the last word has been passed on. */
  async close() {
    if (!this.isOpen) return;
    this.isOpen = false;
    this.microphoneLevel = 0;
    if (!this.microphone) return;
    const allPassedOn = new Promise<void>((resolve) => this.closed.push(resolve));
    this.microphone.port.postMessage({ type: "close" });
    // The audio thread does not answer while the sound is asleep.
    await Promise.race([allPassedOn, new Promise((resolve) => setTimeout(resolve, 200))]);
    this.listen(this.isOpen);
  }

  /** A track that is switched off gives silence: a closed microphone hears nothing, not even in here. */
  private listen(isOn: boolean) {
    for (const track of this.stream?.getAudioTracks() ?? []) track.enabled = isOn;
  }

  end() {
    this.isOver = true;
    document.removeEventListener("visibilitychange", this.wake);
    this.closed.splice(0).forEach((resolve) => resolve());
    stop(this.stream);
    void this.context.close().catch(() => undefined);
  }

  // --- Signals -------------------------------------------------------------------

  /** Short, quiet tones for people who are not looking: `up` opens, `down` closes, `ask` asks for something. */
  cue(kind: "up" | "down" | "ask") {
    const tones = { up: [523, 784], down: [659, 440], ask: [587, 587] }[kind];
    const { currentTime, destination } = this.context;
    tones.forEach((frequency, index) => {
      const begin = currentTime + 0.01 + index * 0.09;
      const tone = new OscillatorNode(this.context, { type: "sine", frequency });
      const volume = new GainNode(this.context, { gain: 0 });
      volume.gain.setValueAtTime(0, begin);
      volume.gain.linearRampToValueAtTime(0.055, begin + 0.012);
      volume.gain.exponentialRampToValueAtTime(0.0001, begin + 0.085);
      tone.connect(volume).connect(destination);
      tone.start(begin);
      tone.stop(begin + 0.09);
    });
  }
}

function stop(stream: MediaStream | null) {
  for (const track of stream?.getTracks() ?? []) track.stop();
}

/** Quiet speech is around 0.01, loud speech around 0.2. People hear that as steps of the same size. */
export function loudness(level: number): number {
  return Math.min(1, Math.max(0, (20 * Math.log10(Math.max(level, 1e-6)) + 52) / 42));
}

async function requestMicrophone(deviceId: string | null): Promise<MediaStream> {
  const audio = { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 };
  try {
    return await navigator.mediaDevices.getUserMedia({
      // Not "exact": if the chosen one is not connected today, any other one is better than none.
      audio: deviceId ? { ...audio, deviceId: { ideal: deviceId } } : audio,
    });
  } catch (error) {
    throw explained(error);
  }
}

function explained(error: unknown): VoiceProblem {
  switch (error instanceof DOMException ? error.name : "") {
    case "NotAllowedError":
    case "SecurityError":
      return VoiceProblem.of(
        "The microphone is blocked",
        "Allow it for this page: click the icon to the left of the address, switch the microphone on, and try again.",
      );
    case "NotFoundError":
    case "OverconstrainedError":
      return VoiceProblem.of("No microphone was found", "Connect one, and try again.");
    case "NotReadableError":
    case "AbortError":
      return VoiceProblem.of(
        "The microphone does not answer",
        "Another program may be using it. Close that program, and try again.",
      );
    default:
      // For whoever looks into it. It would not help the person who wants to talk.
      console.warn("The microphone could not be opened:", error);
      return VoiceProblem.of(
        "The microphone could not be opened",
        "Reload the page, and try again. If that does not help, restart the browser.",
      );
  }
}
