/*
 * The two ends of a voice conversation, on the audio thread of the browser.
 *
 * "microphone" turns what the microphone hears into 16-bit audio with 16,000 samples per
 * second. "speaker" plays the voice of the assistant, which arrives with 24,000 samples per
 * second, sentence by sentence, and says when each of them begins. Neither rate has to fit
 * the audio device: it usually runs at 44,100 or 48,000.
 *
 * Plain JavaScript, because the browser loads it on its own, outside of the application.
 */

const MICROPHONE_RATE = 16_000;
const VOICE_RATE = 24_000;
/** 40 ms per message. */
const PIECE = 640;
/** So much has to be there before a voice begins, so that it does not stumble right away. */
const HEAD_START = VOICE_RATE / 10;
const LEVELS_PER_SECOND = 30;

/** Changes the sample rate. A windowed sinc keeps out what the lower of the two rates cannot carry. */
class Resampler {
  static PHASES = 256;

  constructor(from, to) {
    const cutoff = Math.min(1, to / from) * 0.92;
    this.step = from / to;
    this.half = Math.ceil(12 / cutoff);
    this.size = this.half * 2;
    this.kernels = Array.from({ length: Resampler.PHASES + 1 }, (_, phase) => {
      const kernel = new Float32Array(this.size);
      let sum = 0;
      for (let tap = 0; tap < this.size; tap++) {
        const x = tap - this.half + 1 - phase / Resampler.PHASES;
        const window = 0.5 + 0.5 * Math.cos((Math.PI * x) / this.half);
        const sinc = x === 0 ? 1 : Math.sin(Math.PI * cutoff * x) / (Math.PI * cutoff * x);
        kernel[tap] = Math.abs(x) >= this.half ? 0 : sinc * window;
        sum += kernel[tap];
      }
      return kernel.map((value) => value / sum);
    });
    this.reset();
  }

  reset() {
    // Everything is written twice, so that the last samples always lie next to each other.
    this.seen = new Float32Array(this.size * 2);
    this.at = 0;
    this.phase = 0;
  }

  push(sample) {
    this.seen[this.at] = this.seen[this.at + this.size] = sample;
    this.at = (this.at + 1) % this.size;
  }

  /** The value between the two samples in the middle, at the current phase. */
  value() {
    const kernel = this.kernels[Math.round(this.phase * Resampler.PHASES)];
    let sum = 0;
    for (let tap = 0; tap < this.size; tap++) sum += kernel[tap] * this.seen[this.at + tap];
    return sum;
  }
}

/** How loud it is, some times per second. */
class Meter {
  constructor(port) {
    this.port = port;
    this.length = Math.round(sampleRate / LEVELS_PER_SECOND);
    this.sum = 0;
    this.count = 0;
    this.last = 0;
  }

  add(sample) {
    this.sum += sample * sample;
    if (++this.count < this.length) return;
    const level = Math.sqrt(this.sum / this.count);
    this.sum = this.count = 0;
    if (level > 0.0001 || this.last > 0.0001) this.port.postMessage({ type: "level", level });
    this.last = level;
  }
}

class Microphone extends AudioWorkletProcessor {
  constructor() {
    super();
    this.resampler = new Resampler(sampleRate, MICROPHONE_RATE);
    this.meter = new Meter(this.port);
    this.piece = new Int16Array(PIECE);
    this.filled = 0;
    this.isOpen = false;
    this.port.onmessage = ({ data }) => {
      if (data.type === "open") {
        this.isOpen = true;
        this.filled = 0;
      } else if (data.type === "close") {
        if (this.isOpen) this.send();
        this.isOpen = false;
        // Now everything that was said has been handed over.
        this.port.postMessage({ type: "closed" });
      }
    };
  }

  send() {
    if (!this.filled) return;
    const pcm = this.piece.slice(0, this.filled).buffer;
    this.filled = 0;
    this.port.postMessage({ type: "pcm", pcm }, [pcm]);
  }

  process([input]) {
    const channel = input[0];
    if (!channel || !this.isOpen) return true;
    for (let index = 0; index < channel.length; index++) {
      let sample = 0;
      for (const one of input) sample += one[index];
      sample /= input.length;
      this.meter.add(sample);
      this.resampler.push(sample);
      this.resampler.phase -= 1;
      while (this.resampler.phase < 0) {
        // The phase counts back from the next input sample.
        const before = this.resampler.phase;
        this.resampler.phase = before + 1;
        const value = Math.max(-1, Math.min(1, this.resampler.value()));
        this.piece[this.filled++] = value < 0 ? value * 0x8000 : value * 0x7fff;
        if (this.filled === PIECE) this.send();
        this.resampler.phase = before + this.resampler.step;
      }
    }
    return true;
  }
}

class Speaker extends AudioWorkletProcessor {
  constructor() {
    super();
    this.resampler = new Resampler(VOICE_RATE, sampleRate);
    this.meter = new Meter(this.port);
    /** Audio, sentences that the browser reads out itself ("gap"), and the ends of the turns. */
    this.queue = [];
    this.at = 0;
    this.buffered = 0;
    this.isWaiting = true;
    this.isHeld = false;
    this.isPaused = false;
    this.gain = 1;
    this.fade = 1 / (0.02 * sampleRate);
    this.now = "";
    this.last = 0;
    this.tail = 0;
    this.port.onmessage = ({ data }) => this.receive(data);
  }

  receive(data) {
    switch (data.type) {
      case "audio":
        data.samples = new Int16Array(data.pcm);
        this.buffered += data.samples.length;
        this.queue.push(data);
        break;
      case "gap":
      case "end":
        this.queue.push(data);
        break;
      case "go":
        this.isHeld = false;
        break;
      case "pause":
        this.isPaused = true;
        break;
      case "resume":
        this.isPaused = false;
        break;
      case "clear":
        this.queue = [];
        this.at = this.buffered = 0;
        this.isWaiting = true;
        this.isHeld = this.isPaused = false;
        this.gain = 1;
        this.now = "";
        this.resampler.reset();
        // What can be heard at this moment dies away within some milliseconds, instead of ending in a click.
        this.tail = this.last;
        break;
    }
  }

  /** The next sample of the voice, or 0 when there is none right now. */
  next() {
    while (!this.isHeld && this.queue.length) {
      const item = this.queue[0];
      if (item.type === "audio") {
        if (this.isWaiting) {
          const isComplete = this.queue.some(({ type }) => type !== "audio");
          if (this.buffered < HEAD_START && !isComplete) return 0;
          this.isWaiting = false;
        }
        const name = `${item.turn}/${item.sentence}`;
        if (name !== this.now) {
          this.now = name;
          this.port.postMessage({ type: "started", turn: item.turn, sentence: item.sentence });
        }
        if (this.at < item.samples.length) {
          this.buffered--;
          return item.samples[this.at++] / 0x8000;
        }
        this.at = 0;
      } else if (item.type === "gap") {
        this.isHeld = true;
        this.port.postMessage({ type: "gap", turn: item.turn, sentence: item.sentence });
      } else {
        this.isWaiting = true;
        this.port.postMessage({ type: "done", turn: item.turn });
      }
      this.queue.shift();
    }
    this.isWaiting = true;
    return 0;
  }

  process(_, [output]) {
    const [first, ...others] = output;
    for (let index = 0; index < first.length; index++) {
      const target = this.isPaused ? 0 : 1;
      if (this.gain !== target)
        this.gain = target ? Math.min(1, this.gain + this.fade) : Math.max(0, this.gain - this.fade);
      let value = 0;
      if (this.gain > 0) {
        this.resampler.phase += this.resampler.step;
        while (this.resampler.phase >= 1) {
          this.resampler.push(this.next());
          this.resampler.phase -= 1;
        }
        value = this.resampler.value() * this.gain;
      }
      this.last = value + this.tail;
      this.tail = Math.abs(this.tail) < 1e-4 ? 0 : this.tail * 0.98;
      first[index] = this.last;
      this.meter.add(this.last);
    }
    for (const channel of others) channel.set(first);
    return true;
  }
}

registerProcessor("microphone", Microphone);
registerProcessor("speaker", Speaker);
