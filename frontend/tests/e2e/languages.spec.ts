import type { Page } from "@playwright/test";

import type { Speak } from "@/lib/speak";

import {
  apiOf,
  ask,
  check,
  checkTranslated,
  choose,
  demoPassword,
  emailOf,
  expect,
  invite,
  newcomer,
  signIn,
  signInAs,
  SPEAK,
  test,
  unique,
} from "./helpers";

/*
 * English, Russian and Uzbek. The language of a person goes first, then what was last chosen in this browser,
 * then what the browser asks for. That every page is translated is tested in pages.spec.ts.
 */

const { en, ru, uz } = SPEAK;

const heading = (page: Page, name: string | RegExp) => page.getByRole("heading", { level: 1, name });
/** Behind the sign-in the first page greets people by name. */
const welcome = (t: Speak, name = "Nilufar") => t("What do you need, {name}?", { name });

/** Where people who are signed in choose their language. The menu stays open, and is the first to change. */
async function chooseLanguage(page: Page, before: Speak, after: Speak, name: string) {
  await page.getByRole("button", { name: before("Your account") }).click();
  await page.getByRole("menuitemradio", { name }).click();
  await expect(page.getByRole("menuitem", { name: after("Sign out") })).toBeVisible();
  await page.keyboard.press("Escape");
}

test.describe("in a Russian browser", () => {
  test.use({ locale: "ru-RU" });

  test("the sign-in speaks Russian, and whoever chooses Uzbek keeps it everywhere", async ({
    page,
    request,
    browser,
  }) => {
    const email = await newcomer(request);
    await page.goto("/login");
    await expect(heading(page, ru("Sign in"))).toBeVisible();
    await checkTranslated(page, ru);
    await page.getByLabel(ru("Email")).fill(email);

    await page.getByRole("radio", { name: "O‘zbekcha" }).click();
    await expect(heading(page, uz("Sign in"))).toBeVisible();
    await expect(page).toHaveTitle(`${uz("Sign in")} · Ops Assistant`);
    await checkTranslated(page, uz);
    // What somebody has typed does not get lost.
    await expect(page.getByLabel(uz("Email"))).toHaveValue(email);

    // What the server says is in the same language as the page.
    await signInAs(page, email, uz, "not the password");
    await expect(page.getByText("Pochta yoki parol noto‘g‘ri.")).toBeVisible();
    await signInAs(page, email, uz);
    await expect(heading(page, welcome(uz))).toBeVisible();
    await checkTranslated(page, uz);

    // It belongs to the person now: another computer that is in English follows after the sign-in, and stays so.
    const other = await (await browser.newContext({ locale: "en-US" })).newPage();
    await other.goto("/login");
    await signInAs(other, email, en);
    await expect(heading(other, welcome(uz))).toBeVisible();
    await expect(other.locator("html")).toHaveAttribute("lang", "uz");
    await other.getByRole("button", { name: uz("Your account") }).click();
    await other.getByRole("menuitem", { name: uz("Sign out") }).click();
    await expect(heading(other, uz("Sign in"))).toBeVisible();
    await other.context().close();
  });

  test("an invitation is in Russian, and so is everything after it", async ({ page, request }) => {
    const { path } = await invite(request);
    await page.goto(path);
    await expect(
      heading(page, ru("Join {company}", { company: "Fernhollow IT Services (demo)" })),
    ).toBeVisible();
    await page.getByRole("button", { name: ru("Create account") }).click();
    await expect(page.getByText(ru("Please enter your name."))).toBeVisible();
    await checkTranslated(page, ru);
    await check(page);
    await page.getByLabel(ru("Your name")).fill(unique("Нилуфар Каримова"));
    await page.getByLabel(ru("Choose a password")).fill(demoPassword());
    await page.getByRole("button", { name: ru("Create account") }).click();
    await expect(heading(page, welcome(ru, "Нилуфар"))).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("lang", "ru");
  });

  test("the assistant understands its suggestions, and asks in Russian", async ({ page }) => {
    await signIn(page, "dana");
    await page.getByRole("main").getByRole("button", { name: "Что просрочено в моей команде?" }).click();
    const steps = page.getByRole("list", { name: ru("What the assistant did") });
    await expect(steps.getByRole("button", { name: /^Найти задачи: просроченные/ })).toBeVisible();
    await expect(page.getByRole("button", { name: ru("This helped") })).toBeVisible();

    // The words of a person stay as they are, wherever they appear.
    const title = unique("Принтер не печатает");
    await ask(page, `Create a ticket for Harbor Dental: ${title}`, ru);
    const question = `Создать задачу «${title}» для Harbor Dental Group`;
    await expect(page.getByRole("heading", { name: question })).toBeVisible();
    await checkTranslated(page, ru);
    await check(page);
    await page.getByRole("button", { name: ru("Approve") }).click();
    await expect(page.getByRole("link", { name: new RegExp(`#\\d+ ${title}`) })).toBeVisible();
    await expect(page.getByText(/Создана задача #\d+/).first()).toBeVisible();
  });
});

test("the words change in the middle of work, and nothing gets lost", async ({ page, request }) => {
  const email = await newcomer(request, "en");
  await page.goto("/login?next=/chat");
  await signInAs(page, email, en);
  await expect(heading(page, welcome(en))).toBeVisible();
  await page.getByRole("textbox", { name: en("Message to the assistant") }).fill("Half a sentence");
  for (const [before, t, name] of [
    [en, ru, "Русский"],
    [ru, uz, "O‘zbekcha"],
    [uz, en, "English"],
  ] as const) {
    await chooseLanguage(page, before, t, name);
    await expect(heading(page, welcome(t))).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("lang", t.language);
    await expect(page).toHaveTitle(`${t("New chat")} · Ops Assistant`);
    await expect(page.getByRole("textbox", { name: t("Message to the assistant") })).toHaveValue(
      "Half a sentence",
    );
  }
  await chooseLanguage(page, en, ru, "Русский");
  await expect(heading(page, welcome(ru))).toBeVisible();
  await page.reload();
  await expect(heading(page, welcome(ru))).toBeVisible();
});

test("everybody reads the same news in their own language", async ({ page, request, browser }) => {
  const title = unique("Change the lock");
  const dana = await apiOf(request, "dana");
  const { number } = await dana("POST", "/tasks", { title });
  await signIn(page, "priya", "/activity");
  await expect(page.getByText(`Created task #${number}: ${title}`)).toBeVisible();
  for (const [locale, created] of [
    ["ru-RU", `Создана задача #${number}: ${title}`],
    ["uz-UZ", `#${number} vazifasi yaratildi: ${title}`],
  ] as const) {
    const colleague = await (await browser.newContext({ locale })).newPage();
    await signIn(colleague, "priya", "/activity");
    await expect(colleague.getByText(created)).toBeVisible();
    await colleague.context().close();
  }
});

test.describe("in an Uzbek browser", () => {
  test.use({ locale: "uz-UZ" });

  test("a mistake is explained in Uzbek, by the page and by the server", async ({ page }) => {
    await signIn(page, "priya", "/clients");
    await page.getByRole("button", { name: uz("New client") }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: uz("Add client") }).click();
    await expect(dialog.getByText(uz("Please enter the name."))).toBeVisible();
    // That this team has such a client already, only the server knows.
    await dialog.getByLabel(uz("Name"), { exact: true }).fill("Harbor Dental Group");
    await choose(page, dialog.getByLabel(uz("Team")), "Service Desk");
    await dialog.getByRole("button", { name: uz("Add client") }).click();
    await expect(dialog.getByText("Bu jamoada bunday nomli mijoz allaqachon bor.")).toBeVisible();
    await checkTranslated(page, uz);
  });
});

test("a choice that this version does not know is no choice", async ({ page, baseURL }) => {
  await page.context().addCookies([{ name: "ops_language", value: "tlh", url: baseURL! }]);
  await page.goto("/login");
  await expect(heading(page, en("Sign in"))).toBeVisible();
  await signInAs(page, emailOf("owen"), en);
  await expect(heading(page, welcome(en, "Owen"))).toBeVisible();
});
