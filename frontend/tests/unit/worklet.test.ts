import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it, test } from "vitest";

/* The code of the audio thread, run here with audio that the tests compute themselves. */

type News = Record<string, unknown> & { type: string };
type Processor = {
  port: { news: News[]; postMessage(data: News): void; onmessage: (event: { data: unknown }) => void };
  process(inputs: Float32Array[][], outputs: Float32Array[][]): boolean;
};

const CODE = readFileSync(path.join(import.meta.dirname, "../../public/worklets/voice.js"), "utf8");
const BLOCK = 128;
const RATES = [16_000, 44_100, 48_000, 96_000];

function load(sampleRate: number) {
  const classes: Record<string, new () => Processor> = {};
  class AudioWorkletProcessor {
    port = {
      news: [] as News[],
      onmessage: null,
      postMessage: (data: News) => void this.port.news.push(data),
    };
  }
  new Function("AudioWorkletProcessor", "registerProcessor", "sampleRate", CODE)(
    AudioWorkletProcessor,
    (name: string, one: new () => Processor) => (classes[name] = one),
    sampleRate,
  );
  return { microphone: new classes.microphone!(), speaker: new classes.speaker!() };
}

const tone = (frequency: number, rate: number, seconds: number, loudness = 0.5) =>
  Float32Array.from(
    { length: Math.round(rate * seconds) },
    (_, index) => loudness * Math.sin((2 * Math.PI * frequency * index) / rate),
  );

const loudnessOf = (samples: ArrayLike<number>) => {
  let sum = 0;
  for (let index = 0; index < samples.length; index++) sum += samples[index]! ** 2;
  return Math.sqrt(sum / samples.length) * Math.SQRT2;
};

/** How much of the sound is this tone (its loudness), and how much is anything else. */
function analyse(samples: ArrayLike<number>, frequency: number, rate: number) {
  let [sine, cosine] = [0, 0];
  for (let index = 0; index < samples.length; index++) {
    const angle = (2 * Math.PI * frequency * index) / rate;
    sine += samples[index]! * Math.sin(angle);
    cosine += samples[index]! * Math.cos(angle);
  }
  const wanted = (2 * Math.hypot(sine, cosine)) / samples.length;
  const all = loudnessOf(samples);
  return { wanted, rest: Math.sqrt(Math.max(0, all ** 2 - wanted ** 2)) };
}

const of = (processor: Processor, type: string) => processor.port.news.filter((one) => one.type === type);

// --- Microphone ----------------------------------------------------------------

function speakInto(microphone: Processor, samples: Float32Array, channels = 1) {
  for (let at = 0; at + BLOCK <= samples.length; at += BLOCK)
    microphone.process([Array.from({ length: channels }, () => samples.subarray(at, at + BLOCK))], []);
}

const heard = (microphone: Processor) =>
  Float32Array.from(
    of(microphone, "pcm").flatMap(({ pcm }) => [...new Int16Array(pcm as ArrayBuffer)]),
    (sample) => sample / 0x7fff,
  );

describe("the microphone", () => {
  test.each(RATES)("keeps a voice as it is, at %d samples per second", (rate) => {
    const { microphone } = load(rate);
    microphone.port.onmessage({ data: { type: "open" } });
    speakInto(microphone, tone(1_000, rate, 1));
    const samples = heard(microphone);
    expect(Math.abs(samples.length - 16_000)).toBeLessThanOrEqual(640);
    const { wanted, rest } = analyse(samples.subarray(320, 320 + 14_400), 1_000, 16_000);
    expect(wanted).toBeCloseTo(0.5, 1);
    expect(rest).toBeLessThan(0.005);
    expect(of(microphone, "pcm").every(({ pcm }) => (pcm as ArrayBuffer).byteLength === 1_280)).toBe(true);
  });

  it("leaves out what is too high, instead of turning it into something else", () => {
    const { microphone } = load(48_000);
    microphone.port.onmessage({ data: { type: "open" } });
    speakInto(microphone, tone(11_000, 48_000, 0.5));
    expect(loudnessOf(heard(microphone).subarray(320))).toBeLessThan(0.002);
  });

  it("passes on nothing before it is open, and everything before it is closed", () => {
    const { microphone } = load(48_000);
    speakInto(microphone, tone(500, 48_000, 0.2));
    expect(microphone.port.news).toEqual([]);

    microphone.port.onmessage({ data: { type: "open" } });
    speakInto(microphone, tone(500, 48_000, 0.1));
    microphone.port.onmessage({ data: { type: "close" } });
    expect(Math.abs(heard(microphone).length - 1_600)).toBeLessThanOrEqual(45);
    expect(microphone.port.news.at(-1)).toEqual({ type: "closed" });

    const before = microphone.port.news.length;
    speakInto(microphone, tone(500, 48_000, 0.2));
    expect(microphone.port.news).toHaveLength(before);
  });

  it("mixes two channels, and does not overflow", () => {
    const { microphone } = load(48_000);
    microphone.port.onmessage({ data: { type: "open" } });
    speakInto(microphone, tone(400, 48_000, 0.5, 1.4), 2);
    const samples = heard(microphone);
    // An overflow would jump from the loudest to the lowest value.
    const jumps = samples.slice(1).filter((sample, index) => Math.abs(sample - samples[index]!) > 0.6);
    expect(jumps).toHaveLength(0);
    expect(loudnessOf(samples)).toBeGreaterThan(0.9);
  });
});

// --- Loudspeaker ---------------------------------------------------------------

/** Lets it play for a while, and returns what can be heard. */
function listen(speaker: Processor, rate: number, seconds: number) {
  const all: number[] = [];
  while (all.length < rate * seconds) {
    const output = [new Float32Array(BLOCK), new Float32Array(BLOCK)];
    speaker.process([], [output]);
    expect(output[1]).toEqual(output[0]);
    all.push(...output[0]!);
  }
  return Float32Array.from(all);
}

const say = (speaker: Processor, data: Record<string, unknown>) => speaker.port.onmessage({ data });
const audio = (seconds: number, frequency = 440) =>
  Int16Array.from(tone(frequency, 24_000, seconds), (sample) => sample * 0x7fff).buffer;
const spoken = (speaker: Processor) =>
  speaker.port.news
    .filter(({ type }) => type !== "level")
    .map(({ type, sentence }) => (sentence === undefined ? type : `${type} ${sentence}`));

describe("the loudspeaker", () => {
  test.each(RATES)("plays a voice as it is, at %d samples per second", (rate) => {
    const { speaker } = load(rate);
    say(speaker, { type: "audio", turn: 1, sentence: 0, pcm: audio(1) });
    say(speaker, { type: "end", turn: 1 });
    const { wanted, rest } = analyse(listen(speaker, rate, 0.9).subarray(rate * 0.1, rate * 0.8), 440, rate);
    expect(wanted).toBeCloseTo(0.5, 1);
    expect(rest).toBeLessThan(0.005);
    listen(speaker, rate, 0.2);
    expect(spoken(speaker)).toEqual(["started 0", "done"]);
  });

  it("begins when there is enough not to stumble, or when that is all", () => {
    const { speaker } = load(48_000);
    say(speaker, { type: "audio", turn: 1, sentence: 0, pcm: audio(0.05) });
    expect(loudnessOf(listen(speaker, 48_000, 0.2))).toBe(0);
    say(speaker, { type: "audio", turn: 1, sentence: 0, pcm: audio(0.06) });
    expect(loudnessOf(listen(speaker, 48_000, 0.05))).toBeGreaterThan(0.2);

    const short = load(48_000).speaker;
    say(short, { type: "audio", turn: 1, sentence: 0, pcm: audio(0.05) });
    say(short, { type: "end", turn: 1 });
    expect(loudnessOf(listen(short, 48_000, 0.04))).toBeGreaterThan(0.2);
  });

  it("says which sentence can be heard, and stops where the browser has to read", () => {
    const { speaker } = load(48_000);
    say(speaker, { type: "audio", turn: 1, sentence: 0, pcm: audio(0.2) });
    say(speaker, { type: "gap", turn: 1, sentence: 1 });
    say(speaker, { type: "audio", turn: 1, sentence: 2, pcm: audio(0.2) });
    say(speaker, { type: "end", turn: 1 });
    listen(speaker, 48_000, 1);
    expect(spoken(speaker)).toEqual(["started 0", "gap 1"]);
    expect(loudnessOf(listen(speaker, 48_000, 0.2))).toBe(0);
    say(speaker, { type: "go" });
    listen(speaker, 48_000, 0.3);
    expect(spoken(speaker)).toEqual(["started 0", "gap 1", "started 2", "done"]);
  });

  it("goes on after a pause where it was", () => {
    const { speaker } = load(48_000);
    say(speaker, { type: "audio", turn: 1, sentence: 0, pcm: audio(0.5) });
    say(speaker, { type: "end", turn: 1 });
    listen(speaker, 48_000, 0.2);
    say(speaker, { type: "pause" });
    listen(speaker, 48_000, 0.05);
    expect(loudnessOf(listen(speaker, 48_000, 1))).toBe(0);
    expect(spoken(speaker)).toEqual(["started 0"]);
    say(speaker, { type: "resume" });
    listen(speaker, 48_000, 0.24);
    expect(spoken(speaker)).toEqual(["started 0"]);
    listen(speaker, 48_000, 0.1);
    expect(spoken(speaker)).toEqual(["started 0", "done"]);
  });

  it("is quiet at once when somebody interrupts, without a click, and ready for the next answer", () => {
    const { speaker } = load(48_000);
    say(speaker, { type: "audio", turn: 1, sentence: 0, pcm: audio(2) });
    const before = listen(speaker, 48_000, 0.3);
    say(speaker, { type: "clear" });
    const after = listen(speaker, 48_000, 0.2);
    expect(Math.abs(after[0]! - before.at(-1)!)).toBeLessThan(0.05);
    expect(loudnessOf(after.subarray(48_000 * 0.02))).toBeLessThan(0.001);
    say(speaker, { type: "audio", turn: 2, sentence: 0, pcm: audio(0.2) });
    say(speaker, { type: "end", turn: 2 });
    expect(loudnessOf(listen(speaker, 48_000, 0.3))).toBeGreaterThan(0.2);
    expect(spoken(speaker)).toEqual(["started 0", "started 0", "done"]);
  });
});
