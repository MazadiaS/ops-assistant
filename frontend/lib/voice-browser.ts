/*
 * The speech features of the browser itself. They are used when the server has no speech
 * service: `BrowserEars` turn speech into text, `BrowserVoice` reads out text.
 */

type RecognitionResult = { isFinal: boolean; 0: { transcript: string } };
type RecognitionEvent = { resultIndex: number; results: ArrayLike<RecognitionResult> };

/** Not part of the types of TypeScript, because no standard has been agreed on. */
type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((event: RecognitionEvent) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
};

type WithRecognition = {
  SpeechRecognition?: new () => Recognition;
  webkitSpeechRecognition?: new () => Recognition;
};

const recognitionClass = () => {
  const scope = window as unknown as WithRecognition;
  return scope.SpeechRecognition ?? scope.webkitSpeechRecognition;
};

export const canBrowserListen = () => typeof window !== "undefined" && recognitionClass() !== undefined;

export type EarsListener = {
  /** What it understands so far. It can still change. */
  onGuess: (text: string) => void;
  /** Something was said to its end. Empty when nothing was understood. `began`: when, by `performance.now()`. */
  onText: (text: string, began: number) => void;
  onProblem: (reason: "blocked" | "no-microphone" | "unreachable") => void;
};

/** About this long after a word was spoken, the browser knows it. */
const RECOGNITION_MS = 500;
const MOST_WAITING_MS = 5_000;

export class BrowserEars {
  private recognition: Recognition | null = null;
  private text = "";
  /** When the first word of it was spoken. */
  private began: number | null = null;
  /** It stops by itself after some silence. In a conversation it then begins again. */
  private goesOn = false;

  constructor(private listener: EarsListener) {}

  get isOpen() {
    return this.recognition !== null;
  }

  open(isConversation: boolean) {
    this.goesOn = isConversation;
    if (this.recognition) return;
    const Class = recognitionClass();
    if (!Class) return;
    const recognition = new Class();
    this.recognition = recognition;
    this.forget();
    recognition.lang = "en-US";
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.onresult = (event) => {
      let guess = "";
      for (let index = event.resultIndex; index < event.results.length; index++) {
        const result = event.results[index]!;
        if (result.isFinal) this.text += result[0].transcript;
        else guess += result[0].transcript;
      }
      const understood = (this.text + guess).trim();
      // Sometimes it takes back everything it has guessed.
      this.began = understood ? (this.began ?? performance.now() - RECOGNITION_MS) : null;
      this.listener.onGuess(understood);
      if (this.goesOn && this.text.trim() && !guess) this.deliver();
    };
    recognition.onerror = ({ error }) => {
      const reason =
        error === "not-allowed" || error === "service-not-allowed"
          ? "blocked"
          : error === "audio-capture"
            ? "no-microphone"
            : error === "network"
              ? "unreachable"
              : null;
      if (!reason) return; // "no-speech" and "aborted" are no problems.
      this.goesOn = false;
      this.listener.onProblem(reason);
    };
    recognition.onend = () => {
      if (this.recognition !== recognition) return;
      this.recognition = null;
      if (this.goesOn) {
        if (this.text.trim()) this.deliver();
        this.open(true);
      } else this.deliver();
    };
    recognition.start();
  }

  private deliver() {
    const [text, began] = [this.text.trim(), this.began ?? performance.now()];
    this.forget();
    this.listener.onText(text, began);
  }

  private forget() {
    this.text = "";
    this.began = null;
  }

  /** Finishes the sentence, and passes it on. */
  finish() {
    this.goesOn = false;
    const { recognition } = this;
    recognition?.stop();
    // A recognition that never says that it is done must not keep the conversation waiting.
    setTimeout(() => {
      if (!recognition || recognition !== this.recognition) return;
      recognition.onend?.();
      recognition.abort();
    }, MOST_WAITING_MS);
  }

  /** Hears nothing any more, and forgets what it has heard. */
  close() {
    const recognition = this.recognition;
    this.recognition = null;
    this.goesOn = false;
    this.forget();
    recognition?.abort();
  }
}

const synthesis = () => (typeof window === "undefined" ? undefined : window.speechSynthesis);

export class BrowserVoice {
  /** Resolves when the text has been read out, or when that is not possible. */
  async read(text: string, onStarted: () => void): Promise<void> {
    const voice = synthesis();
    if (!voice || voice.getVoices === undefined) return onStarted();
    await new Promise<void>((resolve) => {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = "en-US";
      // Some browsers never say that they have begun, or finished. Reading takes about 70 ms per letter.
      const latest = setTimeout(resolve, 6_000 + text.length * 120);
      const finish = () => {
        clearTimeout(latest);
        resolve();
      };
      utterance.onstart = onStarted;
      utterance.onend = finish;
      utterance.onerror = finish;
      voice.speak(utterance);
    });
  }

  pause = () => synthesis()?.pause();
  resume = () => synthesis()?.resume();
  stop = () => {
    // A paused voice does not forget what it was asked to say.
    synthesis()?.resume();
    synthesis()?.cancel();
  };
}
