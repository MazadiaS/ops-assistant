import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";

import AxeBuilder from "@axe-core/playwright";
import { expect, test as base, type APIRequestContext, type Locator, type Page } from "@playwright/test";

import type { Language } from "@/lib/languages";
import { english, speaker, type Plain, type Speak } from "@/lib/speak";
import { ru } from "@/lib/words/ru";
import { uz } from "@/lib/words/uz";

export { expect };

/** What is on the pages, in every language. A test looks for `ru("New task")`. */
export const SPEAK: Record<Language, Speak> = {
  en: english,
  ru: speaker("ru", ru),
  uz: speaker("uz", uz),
};

/**
 * What a browser says when the server refuses something, which some tests want: also a connection that
 * was just about to begin when the person signed out. What Next.js says when a page that it was loading
 * in advance is not needed anymore, because the person left. And what Safari's engine says in Linux about
 * a setting that only other browsers know: that the keyboard of a phone makes the page smaller.
 */
const HARMLESS =
  /Failed to load resource|Failed to fetch RSC payload|WebSocket .*response code: 403|"interactive-widget" not recognized/;

/** Every test also fails when the page reports an error, whatever it was about. */
export const test = base.extend({
  page: async ({ page }, use) => {
    const problems: string[] = [];
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error" && !HARMLESS.test(message.text())) problems.push(message.text());
    });
    await use(page);
    expect(problems, "errors in the browser").toEqual([]);
  },
});

/** From the environment, or from the .env file of the project. */
export function demoPassword(): string {
  if (process.env.DEMO_PASSWORD) return process.env.DEMO_PASSWORD;
  const file = readFileSync(new URL("../../../.env", import.meta.url), "utf8");
  const found = /^DEMO_PASSWORD=(.+)$/m.exec(file)?.[1]?.trim();
  if (!found) throw new Error("There is no DEMO_PASSWORD in the environment or in .env");
  return found;
}

export const emailOf = (name: string) => `${name}@fernhollow.example`;

/** The people of the demo company, by first name: morgan is the administrator, priya a manager. */
export async function signIn(page: Page, name: string, path = "/chat") {
  // Without the form, because a test about tasks should not wait for it. auth.spec.ts tests the form.
  const answer = await page.request.post("/api/v1/auth/login", {
    data: { email: emailOf(name), password: demoPassword() },
  });
  expect(answer.status(), await answer.text().then((text) => text.slice(0, 200))).toBe(200);
  await page.goto(path);
}

/** What a colleague does on another computer, without a page of their own. */
export async function apiOf(request: APIRequestContext, name: string) {
  const answer = await request.post("/api/v1/auth/login", {
    data: { email: emailOf(name), password: demoPassword() },
  });
  const headers = { Authorization: `Bearer ${(await answer.json()).access_token}` };
  return async (method: string, path: string, data?: object) => {
    const answer = await request.fetch(`/api/v1${path}`, { method, headers, data });
    expect(answer.ok(), `${method} ${path}: ${answer.status()}`).toBe(true);
    return answer.status() === 204 ? null : answer.json();
  };
}

/** A name that no other test uses: not one that runs at the same time, and not in the last run. */
export const unique = (what: string) => `${what} t${randomUUID().slice(0, 8)}`;

/** An address at which nobody has been invited yet, and the link that is sent there. */
export async function invite(request: APIRequestContext) {
  const email = emailOf(unique("nilufar").replace(" ", "."));
  const morgan = await apiOf(request, "morgan");
  const { link } = await morgan("POST", "/admin/invitations", { email, all_teams: true });
  return { email, path: new URL(link).pathname };
}

/**
 * Somebody new in the company. For tests that change what belongs to a person, such as their language:
 * other tests use the people of the demo company at the same time.
 */
export async function newcomer(request: APIRequestContext, language?: Language) {
  const { email, path } = await invite(request);
  const answer = await request.post(`/api/v1/auth/invitations/${path.split("/").at(-1)}/accept`, {
    data: { full_name: unique("Nilufar Karimova"), password: demoPassword(), language },
  });
  expect(answer.ok(), `the invitation: ${answer.status()}`).toBe(true);
  return email;
}

/** With the form, as people do. */
export async function signInAs(page: Page, email: string, t: Speak, password = demoPassword()) {
  await page.getByLabel(t("Email")).fill(email);
  await page.getByLabel(t("Password"), { exact: true }).fill(password);
  await page.getByRole("button", { name: t("Sign in") }).click();
}

/** Chooses an entry of a Select. */
export async function choose(page: Page, field: Locator, option: string | RegExp) {
  await field.click();
  await page.getByRole("option", { name: option }).click();
}

/** Types into the search of a picker, and takes the first entry that fits. */
export async function pick(page: Page, field: Locator, name: string) {
  await field.click();
  await page.getByRole("combobox", { name: /Search a / }).fill(name);
  await page.getByRole("option", { name }).first().click();
}

export async function ask(page: Page, text: string, t = english) {
  const field = page.getByRole("textbox", { name: t("Message to the assistant") });
  await field.fill(text);
  await page.getByRole("button", { name: t("Send") }).click();
}

/** Nothing sticks out at the side, and people with disabilities can use it as far as a program can tell. */
export async function check(page: Page) {
  // Also not within a part of the page, where it would be cut off or hard to reach. Only what is made to be
  // moved sideways may be wider, such as a table on a phone.
  const wide = await page.evaluate(() =>
    [document.documentElement, ...document.querySelectorAll<HTMLElement>("body *")]
      .filter((one) => one.clientWidth > 2 && one.scrollWidth > one.clientWidth + 1 && one.checkVisibility())
      .filter((one) => !one.matches("input, textarea") && !one.closest(".overflow-x-auto, .sr-only"))
      .filter((one) => {
        const { overflowX, textOverflow } = getComputedStyle(one);
        return one === document.documentElement || (overflowX !== "visible" && textOverflow !== "ellipsis");
      })
      .map((one) => `${one.scrollWidth} in ${one.clientWidth}: ${one.outerHTML.slice(0, 160)}`),
  );
  expect(wide, "parts that are wider than their place").toEqual([]);
  // While something fades in, its colours are too pale. What moves without an end, such as a lamp, does not matter.
  await page.waitForFunction(() =>
    document
      .getAnimations()
      .every((one) => one.playState !== "running" || one.effect?.getComputedTiming().endTime === Infinity),
  );
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
    // The tools of Next.js that only appear during development.
    .exclude("nextjs-portal")
    .analyze();
  const found = violations.map(
    ({ id, help, nodes }) =>
      `${id}: ${help}\n${nodes.map(({ html }) => `   ${html.slice(0, 160)}`).join("\n")}`,
  );
  expect(found, "problems for people with disabilities").toEqual([]);
}

/** The demo company speaks English. Some of what its people have written is also a text of the pages. */
const WRITTEN_BY_PEOPLE = new Set([
  "What is overdue in my team?",
  "How do we unlock an account?",
  "Office Manager",
  "Employee leaves a client",
  "Client",
]);

/** No text of the pages is still in English, whether it can be seen or is only read aloud. */
export async function checkTranslated(page: Page, t: Speak) {
  await expect(page.locator("html")).toHaveAttribute("lang", t.language);
  const said = await page.evaluate(() => {
    const attributes = [
      "aria-label",
      "title",
      "placeholder",
      "alt",
      "aria-roledescription",
      "aria-valuetext",
    ];
    const found = attributes.flatMap((name) =>
      [...document.querySelectorAll(`[${name}]`)].map((one) => one.getAttribute(name) ?? ""),
    );
    const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (texts.nextNode())
      if (!texts.currentNode.parentElement?.closest("script, style"))
        found.push(texts.currentNode.nodeValue ?? "");
    return found.map((text) => text.replace(/\s+/g, " ").trim());
  });
  // Those with a name or a number in them are left out: they look different every time.
  const texts = (Object.keys(ru) as Plain[]).filter(
    (text) => !/[{|]/.test(text) && english(text) !== t(text),
  );
  const originals = new Set(
    texts.map((text) => english(text)).filter((text) => !WRITTEN_BY_PEOPLE.has(text)),
  );
  expect(
    [...new Set(said)].filter((text) => originals.has(text)),
    "still in English",
  ).toEqual([]);
}
