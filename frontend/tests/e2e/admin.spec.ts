import type { Page } from "@playwright/test";

import { choose, emailOf, expect, pick, signIn, test, unique } from "./helpers";

/** A second person, in a browser of their own. */
async function somebodyElse(page: Page) {
  const context = await page.context().browser()!.newContext();
  return context.newPage();
}

test.describe("People", () => {
  test("invite, join, change, a new password, and lock out", async ({ page }) => {
    test.setTimeout(90_000);
    const name = unique("Robin Example");
    const email = `${name.toLowerCase().replaceAll(" ", ".")}@fernhollow.example`;
    await signIn(page, "morgan", "/admin/people");

    await page.getByRole("button", { name: "Invite" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("Email").fill(email);
    await dialog.getByRole("switch", { name: "Field Services" }).click();
    await dialog.getByRole("button", { name: "Create the link" }).click();
    const link = await dialog.getByRole("textbox", { name: "Link" }).inputValue();
    expect(link).toMatch(/^https?:\/\/[^/]+\/invite\/[\w-]{32,}$/);
    await dialog.getByRole("button", { name: "Done" }).click();
    await expect(page.getByRole("listitem").filter({ hasText: email })).toBeVisible();

    // The address in the link is the public one. During development that is not always where the test runs.
    const theirs = await somebodyElse(page);
    await theirs.goto(new URL(link).pathname);
    await expect(theirs.getByText(email)).toBeVisible();
    await theirs.getByLabel("Your name").fill(name);
    await theirs.getByLabel("Choose a password").fill("a rather long password");
    await theirs.getByRole("button", { name: "Create account" }).click();
    await expect(theirs).toHaveURL(/\/chat$/);
    await theirs.goto("/account");
    await expect(theirs.getByRole("main").getByText(/Support, Field Services$/)).toBeVisible();
    await theirs.goto("/admin");
    await expect(theirs.getByText("Only administrators can open this page")).toBeVisible();

    // The same link does not work a second time.
    const late = await somebodyElse(page);
    await late.goto(new URL(link).pathname);
    await expect(late.getByText("This link does not work anymore")).toBeVisible();
    await late.context().close();

    // Another role counts at once, without signing in again.
    await page.reload();
    await page.getByRole("button", { name: `Edit ${name}` }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Job title").fill("Trainee");
    await choose(page, dialog.getByLabel("Role"), /^Manager/);
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByRole("row").filter({ hasText: name })).toContainText("Manager");
    await theirs.goto("/clients");
    await expect(theirs.getByRole("button", { name: "New client" })).toBeVisible();

    await page.getByRole("button", { name: `Edit ${name}` }).click();
    await dialog.getByRole("button", { name: "Link for a new password" }).click();
    const reset = await dialog.getByRole("textbox", { name: "Link" }).inputValue();
    expect(reset).toMatch(/\/reset\/[\w.-]{32,}$/);
    await dialog.getByRole("button", { name: "Cancel" }).click();
    const again = await somebodyElse(page);
    await again.goto(new URL(reset).pathname);
    await again.getByLabel("New password").fill("a completely different one");
    await again.getByRole("button", { name: "Change password" }).click();
    await again.getByRole("link", { name: "Sign in" }).click();
    // Whoever knew the old password is out.
    await theirs.reload();
    await expect(theirs).toHaveURL(/\/login/);
    await again.getByLabel("Email").fill(email);
    await again.getByLabel("Password").fill("a completely different one");
    await again.getByRole("button", { name: "Sign in" }).click();
    await expect(again).toHaveURL(/\/chat$/);

    // They can also change it themselves, if they know the old one. This browser stays signed in.
    await again.goto("/account");
    await again.getByLabel("Current password").fill("not the right password");
    await again.getByLabel("New password").fill("one that only they know");
    await again.getByRole("button", { name: "Change password" }).click();
    await expect(again.getByText("Your current password is not correct.")).toBeVisible();
    await again.getByLabel("Current password").fill("a completely different one");
    await again.getByRole("button", { name: "Change password" }).click();
    await expect(again.getByText(/Your password is changed/)).toBeVisible();
    await again.reload();
    await expect(again.getByLabel("Current password")).toBeVisible();

    await page.getByRole("button", { name: `Edit ${name}` }).click();
    await dialog.getByRole("switch", { name: "Can sign in" }).click();
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("row").filter({ hasText: name })).toContainText("cannot sign in");
    await expect(again).toHaveURL(/\/login/);
    await again.getByLabel("Email").fill(email);
    await again.getByLabel("Password").fill("a completely different one");
    await again.getByRole("button", { name: "Sign in" }).click();
    await expect(again.getByRole("main").getByRole("alert")).toBeVisible();
    await expect(again).toHaveURL(/\/login/);
    await again.context().close();
    await theirs.context().close();
  });

  test("an invitation can be withdrawn", async ({ page }) => {
    const email = `${unique("nobody").replaceAll(" ", ".")}@fernhollow.example`;
    await signIn(page, "morgan", "/admin/people");
    await page.getByRole("button", { name: "Invite" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Email").fill(email);
    await dialog.getByRole("switch", { name: "All teams" }).click();
    await dialog.getByRole("button", { name: "Create the link" }).click();
    const link = await dialog.getByRole("textbox", { name: "Link" }).inputValue();
    await dialog.getByRole("button", { name: "Done" }).click();
    const entry = page.getByRole("listitem").filter({ hasText: email });
    await entry.getByRole("button", { name: "Withdraw" }).click();
    await expect(entry).toHaveCount(0);

    const theirs = await somebodyElse(page);
    await theirs.goto(new URL(link).pathname);
    await expect(theirs.getByText("This link does not work anymore")).toBeVisible();
    await theirs.context().close();
  });

  test("somebody who is here already cannot be invited, and nobody locks themselves out", async ({
    page,
  }) => {
    await signIn(page, "morgan", "/admin/people");
    await page.getByRole("button", { name: "Invite" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Email").fill(emailOf("hana"));
    await dialog.getByRole("switch", { name: "All teams" }).click();
    await dialog.getByRole("button", { name: "Create the link" }).click();
    await expect(dialog.getByRole("alert")).toContainText("already");
    await dialog.getByRole("button", { name: "Cancel" }).click();

    await page.getByRole("button", { name: /^Edit Morgan/ }).click();
    await expect(dialog.getByRole("switch", { name: "Can sign in" })).toBeDisabled();
    await choose(page, dialog.getByLabel("Role"), /^Support/);
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog.getByRole("alert")).toBeVisible();
  });

  test("teams: create, rename, delete, but not one that is in use", async ({ page }) => {
    const name = unique("Night shift");
    await signIn(page, "morgan", "/admin/people");
    await page.getByRole("button", { name: "New team" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name").fill(name);
    await dialog.getByLabel("What it does").fill("Watches the servers at night.");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toHaveCount(0);

    await page.getByRole("button", { name: `Edit ${name}` }).click();
    await dialog.getByLabel("Name").fill(`${name} two`);
    await dialog.getByRole("button", { name: "Save" }).click();
    await page.getByRole("button", { name: `Edit ${name} two` }).click();
    await dialog.getByRole("button", { name: "Delete" }).click();
    // It asks first.
    await dialog.getByRole("button", { name: "Delete", exact: true }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByText(`${name} two`)).toHaveCount(0);

    await page.getByRole("button", { name: "Edit Service Desk" }).click();
    await dialog.getByRole("button", { name: "Delete" }).click();
    await dialog.getByRole("button", { name: "Delete", exact: true }).click();
    await expect(dialog.getByRole("alert")).toBeVisible();
  });
});

test("an exception for one person counts for the next question", async ({ page }) => {
  await signIn(page, "morgan", "/admin/tools");
  const title = "Look up colleagues";
  const remove = page.getByRole("button", { name: `Remove the exception for Renee Castillo: ${title}` });
  // Left over from a run that was stopped.
  await expect(page.getByRole("heading", { name: "Exceptions" })).toBeVisible();
  if (await remove.isVisible()) await remove.click();
  await expect(remove).toHaveCount(0);

  await page.getByRole("button", { name: "Add", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await pick(page, dialog.getByLabel("For whom"), "Renee Castillo");
  await choose(page, dialog.getByLabel("Action"), title);
  await choose(page, dialog.getByLabel("The assistant"), /^Off/);
  await dialog.getByLabel("Why").fill("Only for this test");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(remove).toBeVisible();
  await expect(page.getByText("Only for this test")).toBeVisible();

  const theirs = await somebodyElse(page);
  await signIn(theirs, "renee");
  const question = theirs.getByRole("textbox", { name: "Message to the assistant" });
  await question.fill("Who is in the Field Services team?");
  await question.press("Enter");
  await expect(theirs.getByRole("button", { name: "Stop" })).toHaveCount(0);
  await expect(theirs.getByRole("main").getByText("Owen Becker")).toHaveCount(0);

  // Removed by accident, it can come back with its reason.
  await remove.click();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("Only for this test")).toBeVisible();

  await remove.click();
  await expect(remove).toHaveCount(0);
  await theirs.goto("/chat");
  await question.fill("Who is in the Field Services team?");
  await question.press("Enter");
  await expect(
    theirs
      .getByRole("main")
      .getByText(/Owen Becker/)
      .first(),
  ).toBeVisible();
  await theirs.context().close();
});

test("a permission that was changed by accident is back with one click", async ({ page }) => {
  await signIn(page, "morgan", "/admin/tools");
  const field = page.getByRole("combobox", { name: "Look up colleagues, Admin" });
  const before = (await field.textContent())!;
  await choose(page, field, /^Asks first/);
  await expect(field).toContainText("Asks first");
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(field).toHaveText(before);
  await page.reload();
  await expect(field).toHaveText(before);
});

test("the audit log can be searched, and shows who did what from where", async ({ page }) => {
  await signIn(page, "morgan", "/admin/audit");
  await choose(page, page.getByRole("combobox", { name: "Person" }), "Morgan Ellery");
  await choose(page, page.getByRole("combobox", { name: "What" }), /Signing in/);
  await expect(page).toHaveURL(/what=auth/);
  await page
    .getByRole("table")
    .getByRole("button", { name: /Signed in/ })
    .first()
    .click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("auth.signed_in")).toBeVisible();
  await expect(dialog.getByText("Network address")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);

  await page.getByLabel("Search").fill("there is certainly nothing like this");
  await expect(page.getByText("No entry fits")).toBeVisible();
  await page.getByRole("button", { name: "Clear the filters" }).click();
  await expect(page.getByRole("table")).toBeVisible();
  await expect(page).toHaveURL(/\/admin\/audit$/);

  // What was declined does not look as if it had been done.
  await page.goto("/admin/audit?what=tool.declined");
  await expect(page.getByRole("table").getByRole("button").first()).toHaveText(/^Declined:/);
});

test("an administrator can read a conversation, and that is written down", async ({ page }) => {
  const words = unique("overdue tasks for the audit");
  const theirs = await somebodyElse(page);
  await signIn(theirs, "owen");
  const question = theirs.getByRole("textbox", { name: "Message to the assistant" });
  await question.fill(words);
  await question.press("Enter");
  await expect(theirs).toHaveURL(/\/chat\/[\w-]{36}/);
  await expect(theirs.getByRole("button", { name: "Stop" })).toHaveCount(0);
  const id = theirs.url().split("/").at(-1)!;
  await theirs.context().close();

  await signIn(page, "morgan", "/admin/conversations");
  await page.getByLabel("Search in titles and messages").fill(words);
  // Other conversations about overdue tasks are still in the list until the answer to the search arrives.
  await page
    .getByRole("main")
    .getByRole("link", { name: new RegExp(words, "i") })
    .first()
    .click();
  await expect(page).toHaveURL(new RegExp(`/admin/conversations/${id}`));
  await expect(page.getByText(words).first()).toBeVisible();
  // They can read it, and not write in it.
  await expect(page.getByRole("textbox", { name: "Message to the assistant" })).toHaveCount(0);

  await page.goto(`/admin/audit?conversation=${id}`);
  await expect(
    page
      .getByRole("table")
      .getByRole("button", { name: /read|opened/i })
      .first(),
  ).toBeVisible();
});

test("a workflow: write it, run it, let a step fail, and go on after the correction", async ({ page }) => {
  test.setTimeout(120_000);
  const name = unique("Close an office");
  await signIn(page, "morgan", "/admin/workflows");
  await page.getByRole("link", { name: "New workflow" }).click();
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("What it is good for").fill("When a client gives up one of their offices.");

  await page.getByRole("button", { name: "Add a question" }).click();
  await page.getByRole("textbox", { name: "Question" }).fill("Which client?");
  await choose(page, page.getByRole("combobox", { name: "Answer" }), "A client");
  await page.getByRole("button", { name: "Add a question" }).click();
  await page.getByRole("textbox", { name: "Question" }).last().fill("Street");

  await page.getByRole("button", { name: "Add a step" }).click();
  await page.getByRole("menuitem", { name: /^Create a task/ }).click();
  await page.getByRole("textbox", { name: "Create a task" }).fill("Pick up the equipment");
  const title = page.getByLabel("Title of the task");
  await title.fill("Equipment from ");
  await page.getByRole("button", { name: "Insert something from the workflow" }).first().click();
  await page.getByRole("menuitem", { name: /Street/ }).click();
  await expect(title).toHaveValue(/^Equipment from \{\{.+\}\}$/);
  await choose(page, page.getByRole("combobox", { name: "Client", exact: true }), "Which client?");

  await page.getByRole("button", { name: "Add a step" }).click();
  await page.getByRole("menuitem", { name: /^Call another system/ }).click();
  await page.getByRole("textbox", { name: "Call another system" }).fill("Tell the building");
  // Only when it is used, it turns out that this name belongs to our own network.
  await page.getByLabel("Address").fill("https://localhost/hook");
  await page.getByRole("button", { name: "Add a field" }).click();
  await page.getByLabel("Name of field 1").fill("Street name");
  await expect(page.getByLabel("Name of field 1")).toHaveValue("street_name");
  await page.getByLabel("Value of field 1").fill("closed");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText("private network");

  await page.getByLabel("Address").fill("https://ops-assistant.invalid/hook");
  await page.getByRole("button", { name: "Save" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("textbox", { name: "Secret" })).toHaveValue(/.{32,}/);
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
  await expect(page).toHaveURL(/\/admin\/workflows\/[\w-]{36}$/);
  const editor = page.url();

  await page.goto("/workflows");
  await page.getByRole("button", { name: `Start ${name}` }).click();
  await pick(page, dialog.getByLabel("Which client?"), "Cedar Row Realty");
  await dialog.getByLabel("Street").fill("12 Elm Street");
  await dialog.getByRole("button", { name: "Start" }).click();
  await expect(page).toHaveURL(/\/workflows\/runs\/[\w-]{36}$/);
  await expect(page.getByText("could not be found")).toBeVisible({ timeout: 20_000 });

  // It would try again for minutes. Somebody can also end it.
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByRole("button", { name: "Stop" })).toHaveCount(0);
  await expect(
    page
      .getByRole("main")
      .getByText(/Stopped|Cancelled/)
      .first(),
  ).toBeVisible();
  await page
    .getByRole("main")
    .getByRole("link", { name: /^Task #\d+$/ })
    .click();
  await expect(page.getByRole("heading", { name: "Equipment from 12 Elm Street", level: 1 })).toBeVisible();

  await page.goto(editor);
  await page.getByRole("button", { name: "Make a new one" }).click();
  await expect(dialog.getByRole("textbox", { name: "Secret" })).toHaveValue(/.{32,}/);
  await dialog.getByRole("button", { name: "Done" }).click();
  await page.getByRole("switch", { name: "In use" }).click();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved. It is switched off.")).toBeVisible();
  await page.goto("/workflows");
  await expect(page.getByRole("heading", { name: "Workflows", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: `Start ${name}` })).toHaveCount(0);

  await page.goto(editor);
  await page.getByRole("button", { name: "Delete" }).click();
  await dialog.getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL(/\/admin\/workflows$/);
  await expect(page.getByRole("link", { name })).toHaveCount(0);
});

test("the overview can show other days, and every chart is also a table", async ({ page }) => {
  await signIn(page, "morgan", "/admin");
  await page.getByRole("radio", { name: "7 days" }).click();
  await expect(page).toHaveURL(/days=7/);
  await page.getByRole("button", { name: /table/i }).first().click();
  await expect(page.getByRole("columnheader", { name: "Day" })).toBeVisible();
  await expect(page.getByRole("table").first().getByRole("row")).toHaveCount(8);

  // The list behind a number is about the same days.
  await page.getByRole("radio", { name: "90 days" }).click();
  const person = page.getByRole("main").getByRole("link", { name: "Hana Sato" });
  // Until the new numbers are there, the old ones and their links stay.
  await expect(person).toHaveAttribute("href", /days=90/);
  await person.click();
  await expect(page).toHaveURL(/person=.+&days=90/);
  await expect(page.getByRole("combobox", { name: "When" })).toContainText("Last 90 days");
});

test("the assistant can be changed and tried out before anybody else gets it", async ({ page }) => {
  await signIn(page, "morgan", "/admin/assistant");
  const discard = page.getByRole("button", { name: "Discard", exact: true });
  await expect(page.getByRole("button", { name: "Save draft" })).toBeVisible();
  // Left over from a run that was stopped.
  if (await discard.isVisible()) {
    await discard.click();
    await page.getByRole("dialog").getByRole("button", { name: "Discard", exact: true }).click();
    await expect(discard).toHaveCount(0);
  }

  const instructions = page.getByLabel("For everything");
  const words = unique("Be especially brief");
  await instructions.fill(`${await instructions.inputValue()}\n\n${words}.`);
  await expect(page.getByText("Not saved yet.")).toBeVisible();
  await page.getByLabel("A question to test").fill("What is overdue in my team?");
  await page.getByRole("button", { name: "Ask", exact: true }).click();
  // It saves a draft first, and the answer is about that.
  await expect(page.getByText(/^Draft of version \d+\.$/)).toBeVisible();
  await expect(page.getByText(/There (is one task|are \d+ tasks)/)).toBeVisible();
  await expect(instructions).toHaveValue(new RegExp(words));

  await discard.click();
  await page.getByRole("dialog").getByRole("button", { name: "Discard", exact: true }).click();
  await expect(instructions).not.toHaveValue(new RegExp(words));
  await expect(page.getByText("No changes.")).toBeVisible();
});

test("whoever sets up a new company is told what comes first", async ({ page }) => {
  // The demo company has everything already. So for this page, the server seems to know nothing yet.
  await page.route(/\/api\/v1\/teams$/, (route) => route.fulfill({ json: [] }));
  await page.route(/\/api\/v1\/clients\?/, (route) => route.fulfill({ json: { items: [], total: 0 } }));
  await signIn(page, "morgan");
  const main = page.getByRole("main");
  await expect(main.getByRole("heading", { name: "First steps" })).toBeVisible();
  await expect(main.getByRole("listitem").filter({ hasText: "Upload runbooks" })).toContainText("(done)");
  await expect(main.getByRole("link", { name: "Upload runbooks" })).toHaveCount(0);

  await main.getByRole("link", { name: "Add your clients" }).click();
  await page.getByRole("button", { name: "New client" }).click();
  await page.getByRole("dialog").getByRole("link", { name: "Create one first" }).click();
  await expect(page.getByRole("button", { name: "New team" })).toBeVisible();

  await page.getByRole("link", { name: "New chat" }).click();
  await main.getByRole("button", { name: "Hide" }).click();
  await expect(main.getByRole("heading", { name: "First steps" })).toHaveCount(0);
  await page.reload();
  await expect(main.getByRole("heading", { name: /What do you need/ })).toBeVisible();
  await expect(main.getByRole("heading", { name: "First steps" })).toHaveCount(0);
});
