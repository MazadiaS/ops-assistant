/**
 * Takes the pictures of the start page from the running application, in every language. What they show is real,
 * so they need a language model, the speech service (--profile speech) and the invented company (seed-demo):
 *
 *   npm run pictures                      all of them
 *   npm run pictures -- chat-ru voice-uz  only some: chat, permissions, voice and preview, each with -en, -ru, -uz
 *
 * The answers come from the model and are different every time. Read them before you keep them.
 * It reads the words of the pages from TypeScript, for which Node.js has to be 22.18 or newer.
 */
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";
import sharp from "sharp";

import { ru } from "../lib/words/ru.ts";
import { uz } from "../lib/words/uz.ts";

const BASE = process.env.E2E_BASE_URL ?? "http://localhost:8090";
const SPEECH = process.env.E2E_SPEECH_URL ?? "http://localhost:8021";
const FOLDER = process.env.PICTURES ?? fileURLToPath(new URL("../public/landing/", import.meta.url));
const PASSWORD =
  process.env.DEMO_PASSWORD ??
  readFileSync(new URL("../../.env", import.meta.url), "utf8")
    .match(/^DEMO_PASSWORD=(.+)$/m)[1]
    .trim();

const SIZES = {
  wide: { viewport: { width: 1200, height: 880 }, deviceScaleFactor: 1.75 },
  narrow: { viewport: { width: 390, height: 780 }, deviceScaleFactor: 2.5, hasTouch: true },
};
/** So often it asks the same again, until the answers are short enough. Everybody can ask 20 questions a minute. */
const ATTEMPTS = 5;

/** What is on the keys in each language. In English, a text is its own name, see lib/speak.ts. */
const WORDS = { en: {}, ru, uz };
const LANGUAGES = Object.keys(WORDS);

/** Everybody asks in one language, because the picture also shows what the same person has asked before. */
const CHATS = {
  en: {
    person: "dana",
    questions: [
      "The VPN connects, but the network drives are missing. What is the quickest fix?",
      "And what is due tomorrow at Cedar Row?",
    ],
  },
  ru: {
    person: "marcus",
    questions: [
      "VPN подключается, но сетевых дисков не видно. Как исправить это быстрее всего?",
      "А у Cedar Row у какой задачи срок завтра?",
    ],
  },
  uz: {
    person: "priya",
    questions: [
      "VPN ulanyapti, lekin tarmoq disklari ko‘rinmayapti. Buni qanday tez tuzatsa bo‘ladi?",
      "Cedar Row’da ertaga qaysi vazifaning muddati tugaydi?",
    ],
  },
};

/** A browser of its own for somebody from the demo company. Nobody there has chosen a language, so it decides. */
async function open(browser, name, language, options) {
  const context = await browser.newContext({
    baseURL: BASE,
    locale: { en: "en-US", ru: "ru-RU", uz: "uz-UZ" }[language],
    timezoneId: "America/New_York",
    permissions: ["microphone"],
    ...options,
  });
  const page = await context.newPage();
  const answer = await page.request.post("/api/v1/auth/login", {
    data: { email: `${name}@fernhollow.example`, password: PASSWORD },
  });
  if (!answer.ok()) throw new Error(`${name} cannot sign in: ${answer.status()}`);
  const headers = { Authorization: `Bearer ${(await answer.json()).access_token}` };
  return {
    page,
    t: (text) => WORDS[language][text] ?? text,
    forget: (conversation) => page.request.delete(`/api/v1/chat/conversations/${conversation}`, { headers }),
  };
}

async function keep(page, name) {
  await page.evaluate(() => document.fonts.ready);
  const picture = await sharp(await page.screenshot())
    .webp({ quality: 82, effort: 6 })
    .toFile(join(FOLDER, `${name}.webp`));
  console.log(`${name}.webp`, `${picture.width} × ${picture.height}, ${Math.round(picture.size / 1024)} KB`);
}

/** By day and by night. */
async function keepBoth(page, name) {
  for (const colorScheme of ["light", "dark"]) {
    await page.emulateMedia({ colorScheme });
    await page.waitForTimeout(600);
    await keep(page, `${name}-${colorScheme}`);
  }
}

/** Two questions on a desktop. A phone shows the end of the first answer. */
async function chat(browser, language) {
  const { questions } = CHATS[language];
  // One after the other: each would show the other one in the list on the left.
  await conversation(browser, language, "narrow", questions.slice(0, 1));
  await conversation(browser, language, "wide", questions);
}

/** Nobody can scroll in a picture. So on a desktop, this begins again until everything can be seen at once. */
async function conversation(browser, language, size, questions) {
  const name = `chat-${language}-${size}`;
  for (let attempt = 1; attempt <= ATTEMPTS; attempt++) {
    const { page, t, forget } = await open(browser, CHATS[language].person, language, SIZES[size]);
    await page.goto("/chat");
    for (const [index, question] of questions.entries()) {
      await page.getByRole("textbox", { name: t("Message to the assistant") }).fill(question);
      await page.getByRole("button", { name: t("Send") }).click();
      await page
        .getByRole("button", { name: t("This helped") })
        .nth(index)
        .waitFor({ timeout: 90_000 });
    }
    await page.waitForTimeout(800);
    const tooLong = await page.getByRole("main").getByText(questions[0]).last().evaluate(hiddenPixels);
    const isGood = size === "narrow" || tooLong === 0;
    console.log(`\n${name}, attempt ${attempt}: ${tooLong} pixels longer than the picture`);
    if (isGood) {
      console.log(`${await page.getByRole("main").innerText()}\n`);
      await keepBoth(page, name);
    }
    // The next picture must not show this conversation in the list on the left.
    await forget(page.url().split("/").at(-1));
    await page.context().close();
    if (isGood) return;
  }
  throw new Error(`${name}: after ${ATTEMPTS} attempts, the conversation is still too long for the picture.`);
}

/** Runs in the browser. How far somebody could scroll. */
function hiddenPixels(element) {
  while (element && element.scrollHeight <= element.clientHeight) element = element.parentElement;
  return element ? element.scrollHeight - element.clientHeight : 0;
}

/** Somebody talks into the microphone of a phone, at night. The voice only knows English, whoever it is. */
async function voice(language) {
  const folder = mkdtempSync(join(tmpdir(), "ops-assistant-"));
  const file = join(folder, "question.wav");
  const speech = await fetch(`${SPEECH}/v1/audio/speech`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      model: "pocket-tts",
      voice: "paul",
      input: "What is overdue in my team?",
      response_format: "pcm",
    }),
  });
  writeFileSync(file, wav(Buffer.from(await speech.arrayBuffer())));
  const browser = await chromium.launch({
    args: [
      "--mute-audio",
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
      `--use-file-for-fake-audio-capture=${file}%noloop`,
    ],
  });
  try {
    const { page, t, forget } = await open(browser, "priya", language, {
      ...SIZES.narrow,
      colorScheme: "dark",
    });
    await page.goto("/voice");
    await page.getByRole("radio", { name: t("Open microphone") }).click();
    await page.getByRole("button", { name: t("Start talking") }).click();
    // It may say first what it is going to do. The picture is about the answer.
    const answer = page.getByRole("main").getByText(/\b(one|two|three|four|five|\d+)\b.* overdue/i);
    await answer.first().waitFor({ timeout: 60_000 });
    await page.waitForTimeout(1_900);
    console.log(`\nvoice-${language}\n${await page.getByRole("main").innerText()}\n`);
    await keep(page, `voice-${language}`);
    const chat = await page.getByRole("link", { name: t("Show as chat") }).getAttribute("href");
    await page.getByRole("button", { name: t("Hang up") }).click();
    await forget(chat.split("/").at(-1));
  } finally {
    await browser.close();
    rmSync(folder, { recursive: true });
  }
}

/** With a second of silence before it, for the microphone to open, and a long one after it. */
function wav(speech) {
  const sound = Buffer.concat([Buffer.alloc(48_000), speech, Buffer.alloc(48_000 * 60)]);
  const head = Buffer.alloc(44);
  head.write("RIFF", 0);
  head.writeUInt32LE(36 + sound.length, 4);
  head.write("WAVEfmt ", 8);
  head.writeUInt32LE(16, 16);
  head.writeUInt16LE(1, 20);
  head.writeUInt16LE(1, 22);
  head.writeUInt32LE(24_000, 24);
  head.writeUInt32LE(48_000, 28);
  head.writeUInt16LE(2, 32);
  head.writeUInt16LE(16, 34);
  head.write("data", 36);
  head.writeUInt32LE(sound.length, 40);
  return Buffer.concat([head, sound]);
}

const permissions = (browser, language) =>
  Promise.all(
    Object.entries(SIZES).map(async ([size, options]) => {
      const { page } = await open(browser, "morgan", language, options);
      await page.goto("/admin/tools");
      await page.getByRole("combobox").first().waitFor();
      await keepBoth(page, `permissions-${language}-${size}`);
    }),
  );

/** What others see when somebody passes the link on: the top of the start page, without the keys. */
async function preview(browser, language) {
  const page = await browser.newPage({ baseURL: BASE, viewport: { width: 1200, height: 630 } });
  await page.goto(`/${language}`);
  await page.addStyleTag({ content: "header > :not(p) { visibility: hidden }" });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(600);
  await page.screenshot({ path: join(FOLDER, `preview-${language}.png`) });
  console.log(`preview-${language}.png`);
}

const wanted = process.argv.slice(2);
const languagesOf = (what) =>
  LANGUAGES.filter((language) => wanted.length === 0 || wanted.includes(`${what}-${language}`));
const browser = await chromium.launch();
try {
  await Promise.all([
    ...languagesOf("chat").map((language) => chat(browser, language)),
    ...languagesOf("permissions").map((language) => permissions(browser, language)),
    ...languagesOf("preview").map((language) => preview(browser, language)),
  ]);
  // Alone and one after the other, because speech needs the whole computer.
  for (const language of languagesOf("voice")) await voice(language);
} finally {
  await browser.close();
}
