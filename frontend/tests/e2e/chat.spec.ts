import { ask, expect, signIn, test, unique } from "./helpers";

test("looks something up, shows how, and still knows it after a reload", async ({ page }) => {
  await signIn(page, "priya");
  await page.getByRole("main").getByRole("button", { name: "What is overdue in my team?" }).click();
  await expect(page.getByText(/There (is one task|are \d+ tasks)/)).toBeVisible();
  // The address belongs to this conversation now, without the page having been left.
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);

  const steps = page.getByRole("list", { name: "What the assistant did" });
  await steps.getByRole("button", { name: /Search tasks/ }).click();
  await expect(steps.getByText("What it was given")).toBeVisible();

  await page.reload();
  await expect(page.getByText(/There (is one task|are \d+ tasks)/)).toBeVisible();
  await expect(steps.getByRole("button", { name: /Search tasks/ })).toBeVisible();
});

test("an answer is copied as it is read, also where it contains links", async ({ page }) => {
  await signIn(page, "priya");
  await ask(page, "What is overdue in my team?");
  await expect(page.getByRole("button", { name: "This helped" })).toBeVisible();
  const link = page.getByRole("link", { name: /^#\d+ / });
  const line = page.getByRole("main").getByRole("listitem").filter({ has: link }).first();
  const copied = await line.evaluate((one) => {
    getSelection()!.selectAllChildren(one);
    return getSelection()!.toString();
  });
  expect(copied.trim()).toMatch(/^#\d+ .+, due \w+ \d+$/);
  expect(copied.trim()).toBe((await line.textContent())!.trim());
});

test("asks before it creates something, and does it once it may", async ({ page }) => {
  const title = unique("Scanner is broken");
  await signIn(page, "marcus");
  await ask(page, `Create a ticket for Harbor Dental: ${title}`);
  await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();

  // It is also still there for somebody who comes back later.
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);
  await page.reload();
  await page.getByRole("button", { name: "Approve" }).click();
  await expect(page.getByText(/Done. I created/)).toBeVisible();

  await page.getByRole("link", { name: new RegExp(`#\\d+ ${title}`) }).click();
  await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
  await expect(page.getByText("Harbor Dental Group").first()).toBeVisible();
});

test("an answer is finished even if the page is loaded again in the middle", async ({ page }) => {
  await signIn(page, "marcus");
  await ask(page, "Catch me up on Harbor Dental");
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);
  await page.reload();
  await expect(page.getByText("Catch me up on Harbor Dental").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "This helped" })).toBeVisible();
  await expect(page.getByText(/There are \d+ entries since/)).toBeVisible();
  await expect(page.getByText("The assistant did not finish this.")).toHaveCount(0);
});

test("an answer is finished even if the connection is lost in the middle", async ({ page, context }) => {
  await signIn(page, "dana");
  await ask(page, "Catch me up on Harbor Dental");
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);
  await context.setOffline(true);
  await page.waitForTimeout(1500);
  await context.setOffline(false);
  await expect(page.getByRole("button", { name: "This helped" })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/There are \d+ entries since/)).toBeVisible();
});

test("the assistant can be stopped, and asked again", async ({ page }) => {
  await signIn(page, "dana");
  await ask(page, "Catch me up on Harbor Dental");
  await page.getByRole("button", { name: "Stop the assistant" }).click();
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible();
  // Depending on how far it was, there is half an answer or none.
  const stopped = page.getByText("You stopped the answer here.");
  const none = page.getByText("The assistant did not finish this.");
  await expect(stopped.or(none)).toBeVisible();
  await page.reload();
  await expect(stopped.or(none)).toBeVisible();
  if (await none.isVisible()) {
    await page.getByRole("button", { name: "Try again", exact: true }).click();
    await expect(page.getByText(/There are \d+ entries since/)).toBeVisible();
  }
});

test("another tab sees that the assistant is working, and can stop it", async ({ page, context }) => {
  await signIn(page, "marcus");
  await ask(page, "Tell me about Harbor Dental");
  await expect(page.getByRole("button", { name: "This helped" })).toBeVisible();
  const other = await context.newPage();
  await other.goto(page.url());
  await expect(other.getByRole("button", { name: "This helped" })).toBeVisible();

  await ask(page, "Catch me up on Harbor Dental");
  await other.getByRole("button", { name: "Stop the assistant" }).click();
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible();
  await expect(
    page.getByText("You stopped the answer here.").or(page.getByText("The assistant did not finish this.")),
  ).toBeVisible();
});

test("a typed yes is an OK, too", async ({ page }) => {
  const title = unique("Yes in words");
  await signIn(page, "dana");
  await ask(page, `Create a ticket for Harbor Dental: ${title}`);
  await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();
  await ask(page, "Yes, please");
  await expect(page.getByText(/Done. I created/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: new RegExp(`#\\d+ ${title}`) })).toBeVisible();
});

test("does nothing if somebody declines, or writes something else instead", async ({ page }) => {
  const title = unique("Never wanted");
  await signIn(page, "marcus");
  await ask(page, `Create a ticket for Harbor Dental: ${title}`);
  await page.getByRole("button", { name: "Decline" }).click();
  await expect(page.getByRole("button", { name: /Create the task.*Declined/s })).toBeVisible();
  await expect(page.getByText("All right, I did not create the task.")).toBeVisible();

  await ask(page, `Create a ticket for Harbor Dental: ${title} again`);
  await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();
  await ask(page, "Which of my tasks are due today?");
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);

  await page.goto(`/tasks?q=${encodeURIComponent(title)}`);
  await expect(page.getByText("No task fits")).toBeVisible();
});

test("an approval in one tab shows in the other", async ({ page, context }) => {
  await signIn(page, "marcus");
  await ask(page, `Create a ticket for Harbor Dental: ${unique("Two tabs")}`);
  await expect(page.getByRole("button", { name: "Approve" })).toBeVisible();
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);
  const other = await context.newPage();
  await other.goto(page.url());
  await other.getByRole("button", { name: "Approve" }).click();
  await expect(other.getByText(/Done. I created/)).toBeVisible();
  await expect(page.getByText(/Done. I created/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);
});

test("quotes the knowledge base, and leads to the passage", async ({ page }) => {
  await signIn(page, "dana");
  await page.getByRole("main").getByRole("button", { name: "How do we unlock an account?" }).click();
  await page
    .getByRole("main")
    .getByRole("link", { name: /Locked and expired accounts/ })
    .first()
    .click();
  await expect(page).toHaveURL(/\/knowledge\/.+passage=\d+/);
  await expect(page.getByText("The passage you were looking for")).toBeInViewport();
});

test("a suggestion that ends with dots is finished in the message field", async ({ page }) => {
  await signIn(page, "dana");
  await page.getByRole("main").getByRole("button", { name: "Catch me up on …" }).click();
  const field = page.getByRole("textbox", { name: "Message to the assistant" });
  await expect(field).toBeFocused();
  await expect(field).toHaveValue("Catch me up on ");
  await page.keyboard.type("Harbor Dental");
  await page.keyboard.press("Enter");
  await expect(page.getByText(/There are \d+ entries since/)).toBeVisible();
});

test("a half written message survives a look at another page", async ({ page }) => {
  await signIn(page, "dana");
  const field = page.getByRole("textbox", { name: "Message to the assistant" });
  await field.fill("I was just about to ask");
  await page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name: "Tasks" }).click();
  await expect(page.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();
  await page.goBack();
  await expect(field).toHaveValue("I was just about to ask");
});

test("conversations can be renamed, pinned and deleted", async ({ page }) => {
  const [question, name] = [unique("Tell me about Harbor Dental"), unique("Renamed")];
  await signIn(page, "dana");
  await ask(page, question);
  const list = page.getByRole("navigation", { name: "Conversations" });
  await expect(list.getByRole("link", { name: question })).toBeVisible();

  const menuOf = (title: string) => list.getByRole("button", { name: `More for “${title}”` });
  await menuOf(question).click();
  await page.getByRole("menuitem", { name: "Rename" }).click();
  await page.getByLabel("Title").fill(name);
  await page.getByLabel("Title").press("Enter");
  await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();

  await menuOf(name).click();
  await page.getByRole("menuitem", { name: "Pin" }).click();
  await expect(list.getByRole("link", { name }).getByLabel("Pinned")).toBeVisible();

  await menuOf(name).click();
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(list.getByRole("link", { name })).toHaveCount(0);
  await expect(page).toHaveURL(/\/chat$/);
});

test("a bad answer can be reported, with a reason", async ({ page }) => {
  await signIn(page, "dana");
  await ask(page, "Who is in the Service Desk team?");
  await page.getByRole("button", { name: "This did not help" }).click();
  await page.getByLabel("What was wrong?").fill("One colleague is missing");
  await page.getByRole("dialog").getByRole("button", { name: "Send" }).click();
  await expect(page.getByText("Thank you. Your administrators can see this.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "This did not help" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test("another person cannot open the conversation", async ({ page, browser }) => {
  await signIn(page, "dana");
  await ask(page, "Which of my tasks are due today?");
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/);
  const somebodyElse = await browser.newContext();
  const theirs = await somebodyElse.newPage();
  await signIn(theirs, "marcus", new URL(page.url()).pathname);
  await expect(theirs.getByText("This conversation does not exist.")).toBeVisible();
  await somebodyElse.close();
});
