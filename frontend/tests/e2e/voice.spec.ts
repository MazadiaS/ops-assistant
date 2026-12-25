import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";

import type { Page } from "@playwright/test";

import { check, checkTranslated, expect, signIn, SPEAK, test as base, unique } from "./helpers";

// Real speech through a real microphone interface: the speech service says a sentence, Chromium plays
// it as if it came from a microphone, and the same service turns it into text again.
const SPEECH = process.env.E2E_SPEECH_URL ?? "http://localhost:8021";
const SENTENCE = "How many tasks are overdue in my team?";
const SECONDS_BEFORE = 1.5;
/** Then the same is said again, for those who did not listen at the beginning. */
const SECONDS_BETWEEN = 8;

async function recording(): Promise<string> {
  const answer = await fetch(`${SPEECH}/v1/audio/speech`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model: "pocket-tts", voice: "paul", input: SENTENCE, response_format: "pcm" }),
  });
  if (!answer.ok) throw new Error(`The speech service at ${SPEECH} answered with ${answer.status}`);
  const [rate, words] = [24_000, Buffer.from(await answer.arrayBuffer())];
  const silence = (seconds: number) => Buffer.alloc(Math.round(seconds * rate) * 2);
  const pcm = Buffer.concat([silence(SECONDS_BEFORE), words, silence(SECONDS_BETWEEN), words, silence(120)]);
  const header = Buffer.alloc(44);
  header.write("RIFF", 0);
  header.writeUInt32LE(36 + pcm.length, 4);
  header.write("WAVEfmt ", 8);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20); // PCM
  header.writeUInt16LE(1, 22); // one channel
  header.writeUInt32LE(rate, 24);
  header.writeUInt32LE(rate * 2, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write("data", 36);
  header.writeUInt32LE(pcm.length, 40);
  const file = join(mkdtempSync(join(tmpdir(), "ops-voice-")), "microphone.wav");
  writeFileSync(file, Buffer.concat([header, pcm]));
  return file;
}

const test = base.extend<object, { launchOptions: object }>({
  launchOptions: [
    async ({}, use) => {
      const file = await recording();
      await use({
        args: [
          "--use-fake-ui-for-media-stream",
          "--use-fake-device-for-media-stream",
          `--use-file-for-fake-audio-capture=${file}%noloop`,
        ],
      });
      rmSync(dirname(file), { recursive: true });
    },
    { scope: "worker" },
  ],
});

test.describe.configure({ mode: "serial" });

type Mode = "Hold to talk" | "Open microphone";

async function begin(page: Page, person: string, mode: Mode, t = SPEAK.en) {
  await signIn(page, person, "/voice");
  const name = t(mode === "Hold to talk" ? "mode::Hold to talk" : mode);
  await page.getByRole("radio", { name }).click();
  await page.getByRole("button", { name: t("Start talking") }).click();
  await expect(page.getByRole("button", { name: t("Hang up") })).toBeVisible();
}

const heard = (page: Page) => page.getByRole("main").getByText(/tasks? .*overdue|overdue.* tasks?/i);

async function write(page: Page, text: string, t = SPEAK.en) {
  const field = page.getByRole("textbox", { name: t("Write to the assistant") });
  if (!(await field.isVisible()))
    await page.getByRole("button", { name: t("Type something, such as a name") }).click();
  await field.fill(text);
  await field.press("Enter");
}

test("with an open microphone: listens, answers aloud, and keeps it as text", async ({ page }) => {
  await begin(page, "priya", "Open microphone");
  await expect(heard(page).first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("main").getByText("Speaking")).toBeVisible();
  await expect(
    page
      .getByRole("main")
      .getByText(/There (is one|are \d+)/)
      .first(),
  ).toBeVisible();

  await page.getByRole("button", { name: "Mute" }).click();
  await expect(page.getByRole("button", { name: "Unmute" })).toBeVisible();
  await page.getByRole("button", { name: "Hang up" }).click();
  await page.getByRole("link", { name: "Open as chat" }).click();
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);
  await expect(heard(page).first()).toBeVisible();
  await expect(page.getByLabel("Began by voice")).toBeVisible();
});

test("with the space bar: only hears what is said while it is held", async ({ page }) => {
  await begin(page, "tobias", "Hold to talk");
  await expect(page.getByRole("main").getByText("Ready")).toBeVisible();
  await page.keyboard.down("Space");
  await expect(page.getByRole("button", { name: "Listening…" })).toBeVisible();
  await page.waitForTimeout(SECONDS_BEFORE * 1000 + 3500);
  await page.keyboard.up("Space");
  await expect(heard(page).first()).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("main").getByText("Speaking")).toBeVisible();

  // Enough. It stops at once, and says so in the conversation.
  await page.keyboard.press("Escape");
  await expect(page.getByRole("main").getByText("Ready")).toBeVisible();
});

test("can be interrupted with the space bar, and the next answer can be heard", async ({ page }) => {
  const heardUntilNow: string[] = [];
  page.on("websocket", (socket) =>
    socket.on("framesent", ({ payload }) => {
      const message = typeof payload === "string" ? JSON.parse(payload) : {};
      if (message.type === "playback") heardUntilNow.push(`${message.turn} ${message.state}`);
    }),
  );
  await begin(page, "marcus", "Hold to talk");
  await page.waitForTimeout(SECONDS_BEFORE * 1000 + 2500);
  await write(page, "Who is in the Field Services team?");
  await expect(page.getByRole("main").getByText("Speaking")).toBeVisible();
  await page.getByRole("heading", { level: 1 }).click();
  await page.keyboard.down("Space");
  await expect(page.getByRole("button", { name: "Listening…" })).toBeVisible();
  await page.waitForTimeout(SECONDS_BETWEEN * 1000 + 3000);
  await page.keyboard.up("Space");
  await expect(heard(page).first()).toBeVisible({ timeout: 15_000 });
  await expect.poll(() => heardUntilNow, { timeout: 10_000 }).toContain("2 started");
  expect(heardUntilNow).not.toContain("1 done");
  await page.getByRole("button", { name: "Hang up" }).click();
});

test("asks for an OK, understands yes, and goes on while somebody looks elsewhere", async ({ page }) => {
  const title = unique("Badge reader is dark");
  await begin(page, "dana", "Hold to talk");
  await write(page, `Create a ticket for Harbor Dental: ${title}`);
  await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();
  await expect(page.getByRole("main").getByText("Needs your OK").first()).toBeVisible();
  await write(page, "Yes, please.");
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
  await page
    .getByRole("main")
    .getByRole("link", { name: new RegExp(title) })
    .first()
    .click();
  await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();

  const bar = page.getByRole("region", { name: "Voice conversation" });
  await expect(bar).toBeVisible();
  await bar.getByRole("link", { name: "Back to the conversation" }).click();
  await expect(page).toHaveURL(/\/voice\?conversation=/);
  await page.getByRole("button", { name: "Hang up" }).click();
  await expect(page.getByRole("button", { name: "Start talking" })).toBeVisible();
});

test("on a phone, long names stay inside the page", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await begin(page, "marcus", "Hold to talk");
  await write(page, "What is overdue in my team?");
  const names = page.getByRole("list", { name: "What this is about" }).getByRole("link");
  await expect(names.first()).toBeVisible();
  // One of them has to be cut off, or this test proves nothing.
  const cut = await names.evaluateAll((all) => all.filter((one) => one.scrollWidth > one.clientWidth).length);
  expect(cut).toBeGreaterThan(0);
  const reach = await names.evaluateAll((all) => all.map((one) => one.getBoundingClientRect().right));
  expect(Math.max(...reach)).toBeLessThanOrEqual(360 - 16);
  await page.getByRole("button", { name: "Hang up" }).click();
});

test("says so if somebody is talking in another tab already", async ({ page, context }) => {
  await begin(page, "marcus", "Hold to talk");
  await expect(page.getByRole("main").getByText("Ready")).toBeVisible();
  const other = await context.newPage();
  await other.goto("/voice");
  await other.getByRole("button", { name: "Start talking" }).click();
  await expect(other.getByRole("heading", { name: "You are talking already" })).toBeVisible({
    timeout: 15_000,
  });
  await page.getByRole("button", { name: "Hang up" }).click();
  await other.getByRole("button", { name: "Start again" }).click();
  await expect(other.getByRole("main").getByText("Ready")).toBeVisible();
  await other.getByRole("button", { name: "Hang up" }).click();
});

test("keeps what is written before there is a connection", async ({ page }) => {
  let connect = () => {};
  const isTime = new Promise<void>((resolve) => (connect = resolve));
  await page.route("**/api/v1/voice/ticket", async (route) => {
    await isTime;
    await route.continue();
  });
  await begin(page, "owen", "Hold to talk");
  const room = page.getByRole("main");
  await expect(room.getByText("Connecting")).toBeVisible();
  await write(page, "Who is in the Service Desk team?");
  await expect(room.getByText("Who is in the Service Desk team?")).toBeVisible();
  connect();
  await expect(room.getByText(/Dana Whitfield/).first()).toBeVisible();
});

test("comes back by itself after the connection was lost", async ({ page }) => {
  const cuts: (() => Promise<void>)[] = [];
  await page.routeWebSocket(/\/voice\/ws/, (socket) => {
    socket.connectToServer();
    cuts.push(() => socket.close({ code: 1012 }));
  });
  await begin(page, "hana", "Hold to talk");
  await expect(page.getByRole("main").getByText("Ready")).toBeVisible();
  await write(page, "Who is in the Service Desk team?");
  await expect(
    page
      .getByRole("main")
      .getByText(/Dana Whitfield/)
      .first(),
  ).toBeVisible();
  await cuts[0]!();
  await expect.poll(() => cuts.length).toBe(2);
  await expect(page.getByRole("main").getByText("Ready")).toBeVisible();
  await write(page, "Who is in the Field Services team?");
  await expect(
    page
      .getByRole("main")
      .getByText(/Owen Becker/)
      .first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Hang up" }).click();
});

test.describe("in Russian, on a small phone", () => {
  test.use({ locale: "ru-RU", viewport: { width: 360, height: 740 } });

  test("says that the voice only knows English, and suggests what it understands", async ({ page }) => {
    const t = SPEAK.ru;
    await signIn(page, "dana", "/voice");
    await expect(page.getByText("Голосом ассистент говорит только на английском.")).toBeVisible();
    await begin(page, "dana", "Hold to talk", t);
    await expect(page.getByRole("main").getByText(t("voice::Ready"))).toBeVisible();
    await expect(page.getByText("«What is overdue in my team?»")).toBeVisible();
    await expect(page.getByRole("button", { name: t("Hang up") })).toBeInViewport({ ratio: 1 });
    await checkTranslated(page, t);
    await check(page);

    // Everything around the English answer is in Russian.
    await write(page, `Create a ticket for Harbor Dental: ${unique("Bell is silent")}`, t);
    await expect(page.getByRole("heading", { name: /^Создать задачу «Bell is silent/ })).toBeVisible();
    await expect(page.getByRole("main").getByText(t("Needs your OK")).first()).toBeVisible();
    await checkTranslated(page, t);
    await check(page);
    await page.getByRole("button", { name: t("Decline") }).click();
    await page.getByRole("button", { name: t("Hang up") }).click();
    await expect(page.getByRole("button", { name: t("Start talking") })).toBeVisible();
  });
});
