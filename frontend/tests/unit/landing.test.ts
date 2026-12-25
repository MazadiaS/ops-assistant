// @vitest-environment node
import { existsSync, statSync } from "node:fs";
import path from "node:path";
import { NextRequest } from "next/server";
import { describe, expect, it, test, vi } from "vitest";

import { LANGUAGE_COOKIE, LANGUAGE_HEADER, LANGUAGES, preferredLanguage } from "@/lib/languages";
import { LENGTH, loudnessAt, PAUSE, sceneAt, WAITING, type Part, type Scene } from "@/lib/landing/recording";
import { TEXTS } from "@/lib/landing/texts";
import { SESSION_HINT } from "@/lib/session-hint";
import { config, middleware } from "@/middleware";

test.each([
  ["ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7", "ru"],
  ["uz-Latn-UZ", "uz"],
  ["UZ", "uz"],
  ["en;q=0.5, ru;q=0.9", "ru"],
  ["de-DE,de;q=0.9,uz;q=0.1", "uz"],
  ["de,fr;q=0.9", "en"],
  // Whoever writes "not at all" does not get it.
  ["ru;q=0,de", "en"],
  ["*", "en"],
  [";;,,q=1,;q=x", "en"],
  ["", "en"],
  [null, "en"],
])("a browser that asks for %j gets %s", (accepted, language) => {
  expect(preferredLanguage(accepted)).toBe(language);
});

describe("the texts", () => {
  type Leaf = readonly [path: string, text: string];
  const leaves = (value: unknown, at = ""): Leaf[] =>
    typeof value === "string"
      ? [[at, value]]
      : Object.entries(value as object).flatMap(([key, one]) => leaves(one, `${at}.${key}`));
  const english = leaves(TEXTS.en);

  it.each(["ru", "uz"] as const)("say the same in %s", (language) => {
    const translated = leaves(TEXTS[language]);
    expect(translated.map(([at]) => at)).toEqual(english.map(([at]) => at));
    expect(translated.filter(([, text]) => !text.trim())).toEqual([]);
    for (const [index, [at, text]] of translated.entries()) {
      const original = english[index]![1];
      const links = (one: string) => one.match(/https?:[^)]+/g);
      expect(links(text), at).toEqual(links(original));
      expect(text.includes("{seconds}"), at).toBe(original.includes("{seconds}"));
    }
  });

  it("use only quotation marks and apostrophes that the font has", () => {
    // Of these two, the font has no picture. Uzbek is written with ‘ and ’ here.
    const odd = LANGUAGES.flatMap((one) => leaves(TEXTS[one])).filter(([, text]) => /[ʻʼ'"`]/.test(text));
    expect(odd).toEqual([]);
  });
});

describe("the recording", () => {
  const parts = Object.keys(LENGTH) as Part[];
  const times = (part: Part) => Array.from({ length: Math.ceil(LENGTH[part] * 100) }, (_, one) => one / 100);

  it("begins with the question that waits for the visitor", () => {
    expect(sceneAt("asking", LENGTH.asking)).toBe(WAITING);
    expect(WAITING).toMatchObject({ state: "awaiting_approval", hasCard: true, outcome: null, said: 2 });
    expect(sceneAt("asking", -1)).toMatchObject({ state: "listening", hasCard: false, said: 0 });
  });

  it.each(parts)("%s: whoever can be heard can also be seen", (part) => {
    const unseen = times(part).filter((at) => {
      const { state, isSpeaking } = sceneAt(part, at);
      // While it listens, the line moves too: it takes a moment to be sure that somebody is speaking.
      const isShown = isSpeaking || state === "hearing" || state === "listening";
      return loudnessAt(part, at) > 0 && !isShown;
    });
    expect(unseen).toEqual([]);
    expect(Math.max(...times(part).map((at) => loudnessAt(part, at)))).toBeLessThanOrEqual(1);
    expect(loudnessAt(part, LENGTH[part] + 60)).toBe(0);
  });

  it.each(parts)("%s: nothing is drawn again while nothing changes", (part) => {
    const scenes = new Set<Scene>(times(part).map((at) => sceneAt(part, at)));
    expect(scenes.size).toBeLessThan(12);
  });

  it("creates nothing before somebody has said yes, and nothing at all after a no", () => {
    expect(times("asking").every((at) => sceneAt("asking", at).outcome === null)).toBe(true);
    expect(times("declined").some((at) => sceneAt("declined", at).outcome === "approved")).toBe(false);
  });

  it("has a pause without holes, as long as the start page says", () => {
    for (const [index, { from, to }] of PAUSE.entries()) {
      expect(to).toBeGreaterThan(from);
      if (index > 0) expect(from).toBe(PAUSE[index - 1]!.to);
    }
    const [first, last] = [PAUSE[0], PAUSE.at(-1)!];
    expect(last.to - first.from).toBeCloseTo(6.3, 2);
    // Silence, from the last word of the one to the first word of the other.
    expect(loudnessAt("asking", first.from - 0.06)).toBeGreaterThan(0);
    expect(loudnessAt("asking", last.to + 0.06)).toBeGreaterThan(0);
    const between = times("asking").filter((at) => at > first.from + 0.05 && at < last.to - 0.05);
    expect(between.filter((at) => loudnessAt("asking", at) > 0)).toEqual([]);
  });
});

describe("the files", () => {
  const file = (name: string) => path.join(import.meta.dirname, "../../public/landing", name);

  it.each(Object.entries(LENGTH))("%s.mp3 is as long as the page thinks", (part, seconds) => {
    const BYTES_PER_SECOND = 8_000;
    expect(statSync(file(`${part}.mp3`)).size / BYTES_PER_SECOND).toBeCloseTo(seconds, 0);
  });

  it("exist for every language, both screens, day and night", () => {
    const names = [
      ...LANGUAGES.flatMap((one) => [`chat-${one}`, `permissions-${one}`]).flatMap((name) =>
        ["narrow-light", "narrow-dark", "wide-light", "wide-dark"].map((kind) => `${name}-${kind}.webp`),
      ),
      ...LANGUAGES.flatMap((one) => [`voice-${one}.webp`, `preview-${one}.png`]),
    ];
    expect(names.filter((name) => !existsSync(file(name)))).toEqual([]);
  });
});

describe("who sees what at which address", () => {
  const visit = (address: string, { signedIn = false, language = "en", chosen = "" } = {}) => {
    const headers = new Headers({ host: "ops.example", "accept-language": language });
    const cookies = [signedIn && `${SESSION_HINT}=1`, chosen && `${LANGUAGE_COOKIE}=${chosen}`];
    headers.set("cookie", cookies.filter(Boolean).join("; "));
    const answer = middleware(new NextRequest(`http://ops.example${address}`, { headers }));
    return {
      goesTo: answer.headers.get("location")?.replace("http://ops.example", "") ?? null,
      language: answer.headers.get(`x-middleware-request-${LANGUAGE_HEADER}`),
    };
  };

  it("shows visitors the start page in their language, or in the one of the address", () => {
    expect(visit("/", { language: "ru" })).toEqual({ goesTo: null, language: "ru" });
    expect(visit("/", { language: "de" })).toEqual({ goesTo: null, language: "en" });
    expect(visit("/uz", { language: "ru" })).toEqual({ goesTo: null, language: "uz" });
    expect(visit("/en", { language: "ru" })).toEqual({ goesTo: null, language: "en" });
  });

  it("sends whoever is signed in from the start to the chat, but not from the page of a language", () => {
    expect(visit("/", { signedIn: true }).goesTo).toBe("/chat");
    expect(visit("/ru", { signedIn: true })).toEqual({ goesTo: null, language: "ru" });
  });

  it("keeps everything else behind the page for signing in", () => {
    expect(visit("/tasks?due=overdue").goesTo).toBe("/login?next=%2Ftasks%3Fdue%3Doverdue");
    expect(visit("/fr").goesTo).toBe("/login?next=%2Ffr");
    expect(visit("/ru/tasks").goesTo).toBe("/login?next=%2Fru%2Ftasks");
    expect(visit("/login").goesTo).toBe(null);
  });

  it("speaks the language that was last chosen here, or else the one of the browser", () => {
    for (const [address, signedIn] of [["/login"], ["/invite/abc"], ["/"], ["/tasks", true]] as const) {
      expect(visit(address, { signedIn, language: "ru" })).toEqual({ goesTo: null, language: "ru" });
      expect(visit(address, { signedIn, language: "ru", chosen: "uz" }).language).toBe("uz");
      expect(visit(address, { signedIn, language: "ru", chosen: "xx" }).language).toBe("ru");
    }
    // An address that names a language means it.
    expect(visit("/en", { language: "ru", chosen: "uz" }).language).toBe("en");
  });

  it("can do without a start page", () => {
    vi.stubEnv("LANDING_PAGE", "off");
    expect(visit("/").goesTo).toBe("/login");
    expect(visit("/ru").goesTo).toBe("/");
    expect(visit("/", { signedIn: true }).goesTo).toBe("/chat");
    expect(visit("/login").goesTo).toBe(null);
  });

  it("does not stand between the visitors and the files of the start page", () => {
    const isAsked = (address: string) => config.matcher.some((one) => new RegExp(`^${one}$`).test(address));
    expect(["/", "/ru", "/tasks", "/landings"].filter(isAsked)).toHaveLength(4);
    expect(["/landing/asking.mp3", "/landing/preview-en.png", "/api/v1/me"].filter(isAsked)).toEqual([]);
  });
});
