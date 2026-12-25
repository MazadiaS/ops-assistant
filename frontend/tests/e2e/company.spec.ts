import type { Page } from "@playwright/test";

import { apiOf, choose, expect, signIn, test, unique } from "./helpers";

// These tests change something for everybody. They run one after the other, when no other test is
// running, and put everything back at the end, also when they fail.
test.describe.configure({ mode: "serial" });

type Api = Awaited<ReturnType<typeof apiOf>>;

/** What an administrator would change now: the draft, or the version in use if there is none. */
async function configuration(admin: Api) {
  const versions: { version: number; status: string }[] = await admin("GET", "/admin/assistant");
  const { version } =
    versions.find(({ status }) => status === "draft") ??
    versions.find(({ status }) => status === "published")!;
  return admin("GET", `/admin/assistant/${version}`);
}

async function discardDraft(admin: Api) {
  const { status, basis } = await configuration(admin);
  if (status === "draft") await admin("DELETE", `/admin/assistant/draft?basis=${basis}`);
}

async function colleague(page: Page, name: string) {
  const context = await page.context().browser()!.newContext();
  const theirs = await context.newPage();
  await signIn(theirs, name);
  return theirs;
}

const question = (page: Page) => page.getByRole("textbox", { name: "Message to the assistant" });

test("a new version of the assistant: try it, publish it, go back", async ({ page, request }) => {
  const suggestion = unique("Which servers restarted in the night?");
  const note = unique("Asks about the night");
  const theirs = await colleague(page, "hana");
  const admin = await apiOf(request, "morgan");
  try {
    await signIn(page, "morgan", "/admin/assistant");
    const first = page.getByRole("textbox", { name: "Suggestion 1" });
    const before = await first.inputValue();
    await expect(theirs.getByRole("main").getByText(before)).toBeVisible();
    await first.fill(suggestion);
    await page.getByLabel("For everything").press("ControlOrMeta+End");
    await page.getByLabel("For everything").pressSequentially("\nNever promise a date.");
    await expect(page.getByText("Not saved yet.")).toBeVisible();
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(page.getByText(/Draft of version \d+/)).toBeVisible();

    await page.reload();
    await expect(first).toHaveValue(suggestion);
    await page.getByLabel("A question to test").fill("Who is in the Field Services team?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByText(/Owen Becker/).first()).toBeVisible();
    await expect(page.getByText(/finished after/)).toBeVisible();
    // Aloud it says the same in another way: short, and without anything that has to be read.
    await page.getByRole("switch", { name: "As if spoken" }).click();
    await page.getByLabel("A question to test").fill("Who is in the Service Desk team?");
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByText(/Dana Whitfield/).first()).toBeVisible();
    // A draft is only for whoever writes it.
    await theirs.reload();
    await expect(theirs.getByRole("main").getByText(before)).toBeVisible();

    await page.getByRole("button", { name: "Publish…" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByText("Never promise a date.")).toBeVisible();
    await dialog.getByLabel("What is better in this version?").fill(note);
    await dialog.getByRole("button", { name: "Publish", exact: true }).click();
    await expect(page.getByText(/Version \d+ is in use now\./)).toBeVisible();
    await expect(page.getByText(note)).toBeVisible();
    // Colleagues do not have to load the page again.
    await expect(theirs.getByRole("main").getByText(suggestion)).toBeVisible();

    await page.getByRole("button", { name: "More about the built-in version" }).click();
    await page.getByRole("menuitem", { name: "Compare, and use again" }).click();
    await dialog.getByRole("button", { name: "Use it again" }).click();
    await expect(page.getByText(/It is a copy of the built-in version/)).toBeVisible();
    await expect(theirs.getByRole("main").getByText(before)).toBeVisible();
    await expect(theirs.getByRole("main").getByText(suggestion)).toHaveCount(0);
  } finally {
    await discardDraft(admin);
    await admin("POST", "/admin/assistant/0/restore");
    await theirs.context().close();
  }
});

test("nobody replaces the draft of a colleague without having been told", async ({ page, request }) => {
  const admin = await apiOf(request, "morgan");
  const [mine, theirs] = [unique("Be brief"), unique("Never promise a date")];
  const warning = page.getByText("Somebody has saved something else since you began.");
  const colleagueWrites = async () => {
    const { system_prompt, basis } = await configuration(admin);
    await admin("PUT", "/admin/assistant/draft", { system_prompt: `${system_prompt}\n\n${theirs}.`, basis });
  };
  try {
    await signIn(page, "morgan", "/admin/assistant");
    const field = page.getByLabel("For everything");
    await field.fill(`${await field.inputValue()}\n\n${mine}.`);
    await colleagueWrites();
    await expect(warning).toBeVisible();
    await expect(field).toHaveValue(new RegExp(mine));
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect(page.getByText(/^Draft of version \d+\.$/)).toBeVisible();
    await expect(warning).toHaveCount(0);
    const { system_prompt } = await configuration(admin);
    expect([system_prompt.includes(mine), system_prompt.includes(theirs)]).toEqual([true, false]);

    // Who has not changed anything just sees what is new.
    await colleagueWrites();
    await expect(field).toHaveValue(new RegExp(`${mine}.*${theirs}`, "s"));
    await expect(warning).toHaveCount(0);
  } finally {
    await discardDraft(admin);
  }
});

test("the name of the company changes everywhere at once", async ({ page, request }) => {
  const theirs = await colleague(page, "tobias");
  const admin = await apiOf(request, "morgan");
  const { company_name } = await admin("GET", "/admin/settings");
  const changed = unique("Fernhollow and Sons");
  try {
    await signIn(page, "morgan", "/admin/settings");
    await page.getByLabel("Name").fill(changed);
    await page.getByRole("button", { name: "Save" }).first().click();
    await expect(page.getByText("Saved.", { exact: true })).toBeVisible();
    await expect(theirs.getByRole("complementary").getByText(changed)).toBeVisible();
  } finally {
    await admin("PATCH", "/admin/settings", { company_name });
    await theirs.context().close();
  }
});

test("a budget that is used up stops the assistant, and nothing else", async ({ page, request }) => {
  const admin = await apiOf(request, "morgan");
  const { monthly_budget } = await admin("GET", "/admin/settings");
  const theirs = await colleague(page, "marcus");
  try {
    await signIn(page, "morgan", "/admin/settings");
    const field = page.getByLabel("Budget for a month, in dollars");
    await field.fill("a lot");
    await expect(page.getByText("Please enter an amount, such as 150.")).toBeVisible();
    await field.fill("0.01");
    await page.getByRole("button", { name: "Save" }).last().click();
    await expect(page.getByText("The new limits count from now on.")).toBeVisible();

    await question(theirs).fill("What are my tasks?");
    await question(theirs).press("Enter");
    await expect(theirs.getByRole("main").getByText(/budget for the assistant is used up/)).toBeVisible();
    // What somebody wrote is not lost.
    await expect(theirs.getByRole("main").getByText("What are my tasks?")).toBeVisible();
    await page.goto("/admin");
    await expect(page.getByText("It is used up, so the assistant does not answer")).toBeVisible();
    await theirs.goto("/tasks");
    await expect(theirs.getByRole("main").getByRole("table").getByRole("row").nth(1)).toBeVisible();

    await admin("PATCH", "/admin/settings", { monthly_budget: null });
    await theirs.goto("/chat");
    await question(theirs).fill("What are my tasks?");
    await question(theirs).press("Enter");
    await expect(theirs.getByRole("main").getByText(/There (is|are) \d+ task/)).toBeVisible();
  } finally {
    await admin("PATCH", "/admin/settings", { monthly_budget });
    await theirs.context().close();
  }
});

test("what a role may do changes with the next question", async ({ page, request }) => {
  const admin = await apiOf(request, "morgan");
  const theirs = await colleague(page, "dana");
  const ask = async (text: string) => {
    await theirs.goto("/chat");
    await question(theirs).fill(text);
    await question(theirs).press("Enter");
  };
  const title = unique("Replace the toner");
  try {
    await signIn(page, "morgan", "/admin/tools");
    const field = page.getByRole("combobox", { name: "Create a task, Support" });
    await expect(field).toContainText("Asks first");
    await choose(page, field, /^Off/);
    await expect(field).toContainText("Off");
    await expect(field).toBeEnabled();
    await ask(`Create a ticket for Harbor Dental Group: ${title}`);
    await expect(theirs.getByRole("button", { name: "Stop" })).toHaveCount(0);
    await expect(theirs.getByRole("main").getByRole("button", { name: "This helped" })).toBeVisible();
    await expect(theirs.getByRole("button", { name: "Approve" })).toHaveCount(0);

    await choose(page, field, /^On its own/);
    await expect(field).toContainText("On its own");
    await ask(`Create a ticket for Harbor Dental Group: ${title}`);
    await expect(theirs.getByRole("main").getByText(/Done\. I created/)).toBeVisible();
    await theirs
      .getByRole("main")
      .getByRole("link", { name: new RegExp(title) })
      .first()
      .click();
    await expect(theirs.getByRole("heading", { name: title, level: 1 })).toBeVisible();
  } finally {
    await admin("PUT", "/admin/tools/create_task/roles/support", { permission: "ask" });
    await theirs.context().close();
  }
});
