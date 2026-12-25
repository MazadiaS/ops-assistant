import type { Page } from "@playwright/test";

import type { Plain } from "@/lib/speak";

import { check, checkTranslated, expect, signIn, SPEAK, test } from "./helpers";

/**
 * Every page, for those who can do the most there. Something real is opened where a page is about one thing.
 * A heading is either a text of the pages, or what people have written.
 */
const PAGES: { name: string; person: string; path: string; heading: Plain | RegExp; open?: RegExp }[] = [
  { name: "chat", person: "priya", path: "/chat", heading: /Priya/ },
  { name: "voice", person: "priya", path: "/voice", heading: "Talk with the assistant" },
  { name: "tasks", person: "priya", path: "/tasks", heading: "Tasks" },
  { name: "a task", person: "priya", path: "/tasks/1001", heading: /X-ray viewer/ },
  { name: "clients", person: "priya", path: "/clients", heading: "Clients" },
  { name: "a client", person: "priya", path: "/clients", heading: /Harbor/, open: /Harbor Dental Group/ },
  { name: "knowledge", person: "priya", path: "/knowledge", heading: "Knowledge" },
  { name: "a search", person: "priya", path: "/knowledge?q=how+to+unlock+an+account", heading: "Knowledge" },
  {
    name: "a document",
    person: "priya",
    path: "/knowledge",
    heading: /VPN/,
    open: /VPN connection problems/,
  },
  { name: "workflows", person: "priya", path: "/workflows", heading: "Workflows" },
  { name: "activity", person: "priya", path: "/activity", heading: "Activity" },
  { name: "history", person: "priya", path: "/history", heading: "Your conversations" },
  { name: "account", person: "priya", path: "/account", heading: "Your account" },
  { name: "admin", person: "morgan", path: "/admin", heading: "Overview" },
  { name: "admin conversations", person: "morgan", path: "/admin/conversations", heading: "Conversations" },
  { name: "admin assistant", person: "morgan", path: "/admin/assistant", heading: "Assistant" },
  { name: "admin permissions", person: "morgan", path: "/admin/tools", heading: "Permissions" },
  { name: "admin workflows", person: "morgan", path: "/admin/workflows", heading: "Workflows" },
  {
    name: "admin workflow",
    person: "morgan",
    path: "/admin/workflows",
    heading: /New client onboarding/,
    open: /New client onboarding/,
  },
  { name: "admin people", person: "morgan", path: "/admin/people", heading: "People" },
  { name: "admin audit log", person: "morgan", path: "/admin/audit", heading: "Audit log" },
  { name: "admin settings", person: "morgan", path: "/admin/settings", heading: "Settings" },
];

async function open(page: Page, one: (typeof PAGES)[number], t = SPEAK.en) {
  await signIn(page, one.person, one.path);
  if (one.open) await page.getByRole("main").getByRole("link", { name: one.open }).first().click();
  const name = typeof one.heading === "string" ? t(one.heading) : one.heading;
  await expect(page.getByRole("heading", { level: 1, name, exact: true })).toBeVisible();
  // The skeletons are gone, everything has arrived.
  await expect(page.getByRole("main").getByText(t("Loading…"))).toHaveCount(0);
}

for (const one of PAGES) {
  test(`${one.name}: light, on a desktop`, async ({ page }) => {
    await open(page, one);
    await check(page);
  });

  test(`${one.name}: dark, on a phone`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await page.setViewportSize({ width: 360, height: 740 });
    await open(page, one);
    await check(page);
  });
}

// Their words are longer than the English ones, and a phone has the least room for them.
for (const [language, locale] of [
  ["ru", "ru-RU"],
  ["uz", "uz-UZ"],
] as const)
  test.describe(`in ${language}, on a phone`, () => {
    test.use({ locale, viewport: { width: 360, height: 740 } });

    for (const one of PAGES)
      test(one.name, async ({ page }) => {
        await open(page, one, SPEAK[language]);
        await checkTranslated(page, SPEAK[language]);
        await check(page);
      });
  });

test("the sign-in page", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  await check(page);
});
