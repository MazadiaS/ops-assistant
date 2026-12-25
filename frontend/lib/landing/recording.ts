import type { ShownState } from "@/lib/voice";

/**
 * A conversation that really took place, on December 25, 2026, with the invented company and DeepSeek Flash
 * as the language model. It was held twice, once with a yes at the end and once with a no. The sound is in
 * public/landing. This file says what happened when, in seconds.
 */
export type Part = "asking" | "approved" | "declined";

export const LENGTH: Record<Part, number> = { asking: 27.97, approved: 8.42, declined: 11.03 };

/** What there is to see at a certain moment. */
export interface Scene {
  state: ShownState;
  hasLookedUp: boolean;
  hasCard: boolean;
  outcome: "approved" | "declined" | null;
  /** How many sentences of its answer have begun. */
  said: number;
  /** One of them can be heard right now. The last one that has begun. */
  isSpeaking: boolean;
}

type Moment = readonly [at: number, change: Partial<Scene>];

const SILENCE: Scene = {
  state: "listening",
  hasLookedUp: false,
  hasCard: false,
  outcome: null,
  said: 0,
  isSpeaking: false,
};

const speaks = (said: number): Partial<Scene> => ({ state: "speaking", said, isSpeaking: true });

const ASKING = play(SILENCE, [
  [0, {}],
  [0.37, { state: "hearing" }],
  [5.56, { state: "transcribing" }],
  [6.18, { state: "thinking" }],
  [9.01, { state: "working" }],
  [9.05, { state: "thinking", hasLookedUp: true }],
  [10.5, { state: "awaiting_approval", hasCard: true }],
  [10.74, speaks(1)],
  [16.1, speaks(2)],
  [27.62, { state: "awaiting_approval", isSpeaking: false }],
]);

/** Everything has been said, and it waits for the OK. The page begins like this. */
export const WAITING: Scene = ASKING.at(-1)![1];

const SCENES: Record<Part, (readonly [number, Scene])[]> = {
  asking: ASKING,
  approved: play({ ...WAITING, said: 0 }, [
    [0, { state: "thinking" }],
    [0.06, { outcome: "approved" }],
    [1.7, speaks(1)],
    [5.54, speaks(2)],
    [8.02, { state: "idle", isSpeaking: false }],
  ]),
  declined: play({ ...WAITING, said: 0 }, [
    [0, { state: "thinking", outcome: "declined" }],
    [1.93, speaks(1)],
    [3.69, speaks(2)],
    [6.01, speaks(3)],
    [10.74, { state: "idle", isSpeaking: false }],
  ]),
};

function play(before: Scene, moments: Moment[]): (readonly [number, Scene])[] {
  let scene = before;
  return moments.map(([at, change]) => [at, (scene = { ...scene, ...change })] as const);
}

/** The same object as before as long as nothing has changed. */
export function sceneAt(part: Part, seconds: number): Scene {
  return (SCENES[part].findLast(([at]) => at <= seconds) ?? SCENES[part][0]!)[1];
}

/** How loud it is, from 0 to 1, as the application measures it. */
export function loudnessAt(part: Part, seconds: number): number {
  return parseInt(LOUDNESS[part][Math.floor(seconds / STEP)] ?? "0", 36) / 35;
}

/** One character for each twentieth of a second, from 0 (silence) to z (loud). */
const STEP = 0.05;
const LOUDNESS: Record<Part, string> = {
  asking:
    "000pggsxxxomtvunutqefqwwosmrvusdoqqoe0rvuqi8000000eprbentslmsvq2qsrrpnuuiiokfnpcph29rsutp9" +
    "dmgegf800000000000000000000000000000000000000000000000000000000000000000000000000000000000" +
    "0000000000000000000000000000000000000000007fvwxtdesxyxermfmssqngg0a0000000000eryypluwvmuqn" +
    "ncisvqsqorsrbmqnlpf08qnnl9504kmirtkqknopcjmdirrm006000000000hnqponond200000000000szyiprlkl" +
    "k8b00000000000005nrsvwvuq0gjljc00000000000twxshlljg080000000000000000knmnwvuwxolfsrqpoe000" +
    "00000kuvumdsmkjtuuttsttrqpqpe000000betupqof0ppmhce44000000000000000000frtxwskfh67dsnususro" +
    "lefsrpomja000000000",
  approved:
    "0000000000000000000000000000000000000000rxvuzu9wyvmrwxqqvpbkr8orc0dgtvxpgvumnpkisl0fflrkmt" +
    "vorqdsqqapoboplg06000000000000asnmuwuuwqjfswvur6npicnttssrqomkkk20000000000000",
  declined:
    "00000000000000000000000000000000000000000000008suqxxwibsutp9mhdrn8hhb0700000000000okkvyshw" +
    "xvvsjirqooicn0doqomkjjf60000000000000000doyzzzyxtchtrtusgjsvugmtunkhrqnnnmge850lqgsmnub9st" +
    "nmlkqrsttsrrkhqf5hqrsssqo0dihg6000000000",
};

/**
 * What it did between the last word of the person (4.83) and the first word of its answer (11.13).
 * The model did not run on the same computer as everything else.
 */
export const PAUSE = [
  { what: "listens", from: 4.83, to: 5.56, isModel: false },
  { what: "writes", from: 5.56, to: 6.18, isModel: false },
  { what: "thinks", from: 6.18, to: 9.01, isModel: true },
  { what: "looksUp", from: 9.01, to: 9.05, isModel: false },
  { what: "prepares", from: 9.05, to: 10.5, isModel: true },
  { what: "speaks", from: 10.5, to: 11.13, isModel: false },
] as const;
