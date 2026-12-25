import { choose, expect, pick, signIn, test, unique } from "./helpers";

test.describe("Tasks", () => {
  test("by hand: create, change everything, comment", async ({ page }) => {
    const title = unique("Replace the door sensor");
    await signIn(page, "marcus", "/tasks");
    await page.getByRole("button", { name: "New task" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "Create task" }).click();
    await expect(dialog.getByText("Please say in a few words what this is about.")).toBeVisible();
    await dialog.getByLabel("What is it about?").fill(title);
    await dialog.getByLabel("Details").fill("Second floor, **left** door.");
    await pick(page, dialog.getByLabel("Client"), "Harbor Dental Group");
    await choose(page, dialog.getByLabel("Priority"), "High");
    await dialog.getByRole("button", { name: "Create task" }).click();
    await expect(dialog).toHaveCount(0);

    await page.getByLabel("Search tasks").fill(title);
    await page.getByRole("main").getByRole("link", { name: title }).click();
    await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
    await expect(page.locator("strong", { hasText: "left" })).toBeVisible();

    const properties = page
      .getByRole("complementary", { name: "Properties" })
      .or(page.getByLabel("Properties"));
    await choose(page, properties.getByLabel("Status"), "In progress");
    await choose(page, properties.getByLabel("Priority"), "Urgent");
    await pick(page, properties.getByLabel("Assigned to"), "Dana Whitfield");
    await properties.getByLabel("Due").fill("2030-03-04");
    await properties.getByLabel("Due").press("Tab");

    await page.getByLabel("Your comment", { exact: true }).fill("The part is ordered.");
    await page.getByRole("button", { name: "Add comment" }).click();
    await expect(page.getByLabel("Your comment", { exact: true })).toHaveValue("");
    await expect(page.getByText("The part is ordered.", { exact: true })).toBeVisible();
    await expect(page.getByText("Sending…")).toHaveCount(0);

    await page.reload();
    await expect(properties.getByLabel("Status")).toContainText("In progress");
    await expect(properties.getByLabel("Priority")).toContainText("Urgent");
    await expect(properties.getByLabel("Assigned to")).toContainText("Dana Whitfield");
    await expect(properties.getByLabel("Due")).toHaveValue("2030-03-04");
    await expect(page.getByText("The part is ordered.", { exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("What is it about?").fill(`${title}, twice`);
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("heading", { name: `${title}, twice`, level: 1 })).toBeVisible();

    // The own words can be corrected later, and everybody sees that they were.
    await page.getByRole("button", { name: "Edit your comment" }).click();
    await page.getByLabel("Your comment, corrected").fill("Two parts are ordered.");
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Two parts are ordered.", { exact: true })).toBeVisible();
    await expect(page.getByText("The part is ordered.", { exact: true })).toHaveCount(0);
    await expect(page.getByText("(edited)")).toBeVisible();
    await expect(page.getByRole("button", { name: "Edit your comment" })).toBeFocused();
  });

  test("the way back leads to the same filters, the same place and the same entry", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 420 });
    await signIn(page, "morgan", "/tasks");
    await choose(page, page.getByRole("combobox", { name: "Priority" }), "Normal");
    await expect(page).toHaveURL(/priority=normal/);
    const list = page.url();
    const content = page.locator("#content");
    const table = page.getByRole("main").getByRole("table");
    await expect(table.getByText("High", { exact: true })).toHaveCount(0);
    // By its name: other tests create tasks at the same time.
    const title = (await table.getByRole("link").nth(7).textContent())!;
    const entry = table.getByRole("link", { name: title, exact: true });
    await entry.scrollIntoViewIfNeeded();
    const top = await content.evaluate((element) => element.scrollTop);
    expect(top).toBeGreaterThan(100);

    for (const goBack of [
      () => page.getByRole("main").getByRole("link", { name: "Tasks" }).click(),
      () => page.goBack().then(() => undefined),
    ]) {
      await entry.click();
      await expect(page.getByRole("heading", { level: 1 })).toContainText(title);
      await goBack();
      await expect(page).toHaveURL(list);
      await expect(entry).toBeFocused();
      await expect.poll(() => content.evaluate((element) => element.scrollTop)).toBe(top);
    }
    // For the keyboard there is a link to the page itself, and not to the entry from before.
    const skip = page.getByRole("link", { name: "Skip to the page" });
    await skip.focus();
    await skip.press("Enter");
    await expect(content).toBeFocused();
    await expect(page).toHaveURL(list);
  });

  test("filters are part of the address, and overdue never means finished", async ({ page }) => {
    await signIn(page, "priya", "/tasks");
    await choose(page, page.getByRole("combobox", { name: "Due" }), "Overdue");
    await expect(page).toHaveURL(/due=overdue/);
    const rows = page.getByRole("main").getByRole("table").getByRole("row");
    await expect(rows.nth(1)).toBeVisible();
    await expect(page.getByRole("main").getByRole("table")).not.toContainText("Done");

    await page.reload();
    await expect(page.getByRole("combobox", { name: "Due" })).toContainText("Overdue");
    await expect(rows.nth(1)).toBeVisible();
  });

  test("the person who gets a task hears of it at once", async ({ page, browser }) => {
    const title = unique("Call the baker back");
    await signIn(page, "hana", "/clients");
    const theirs = await (await browser.newContext()).newPage();
    await signIn(theirs, "tobias", "/tasks");
    await theirs.getByRole("button", { name: "New task" }).click();
    const dialog = theirs.getByRole("dialog");
    await dialog.getByLabel("What is it about?").fill(title);
    await pick(theirs, dialog.getByLabel("Assigned to"), "Hana Sato");
    await dialog.getByRole("button", { name: "Create task" }).click();
    await expect(dialog).toHaveCount(0);
    await theirs.context().close();

    await page.getByRole("button", { name: /Notifications, .* new/ }).click();
    await page.getByRole("button", { name: new RegExp(title) }).click();
    await expect(page.getByRole("heading", { name: title, level: 1 })).toBeVisible();
  });
});

test.describe("Clients", () => {
  test("a manager adds one, changes it, and looks after the contacts", async ({ page }) => {
    const name = unique("Willow Creek Bakery");
    await signIn(page, "priya", "/clients");
    await page.getByRole("button", { name: "New client" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name", { exact: true }).fill(name);
    await dialog.getByLabel("Website").fill("not an address");
    await dialog.getByRole("button", { name: "Add client" }).click();
    await expect(dialog.getByText("It should be like")).toBeVisible();
    await dialog.getByLabel("Website").fill("willow.example");
    await dialog.getByLabel("Monthly value in dollars").fill("1250");
    await dialog.getByRole("button", { name: "Add client" }).click();
    await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
    await expect(page.getByText("$1,250")).toBeVisible();
    await expect(page.getByRole("link", { name: "willow.example" })).toHaveAttribute(
      "href",
      /^https:\/\/willow\.example\/?$/,
    );

    await page.getByRole("button", { name: "Edit", exact: true }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Plan").fill("Managed Core");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByLabel("Agreement")).toContainText("Managed Core");

    const contacts = page
      .getByRole("region", { name: "Contacts" })
      .or(page.locator("section", { hasText: "Contacts" }));
    await contacts.getByRole("button", { name: "Add" }).first().click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Name", { exact: true }).fill("Robin Field");
    await dialog.getByLabel("Phone").fill("(614) 555-0100");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Robin Field", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Edit Robin Field" }).click();
    await dialog.getByRole("button", { name: "Remove…" }).click();
    await dialog.getByRole("button", { name: "Keep it" }).click();
    await dialog.getByRole("button", { name: "Remove…" }).click();
    await dialog.getByRole("button", { name: "Remove", exact: true }).click();
    await expect(page.getByText("Robin Field", { exact: true })).toHaveCount(0);

    const note = page.getByLabel("A note about this client");
    await note.fill("Visited the new ovens.");
    await page.getByRole("button", { name: "Log it" }).click();
    // It is not in the field anymore, but in the list.
    await expect(note).toHaveValue("");
    await expect(page.getByText("Visited the new ovens.")).toBeVisible();
    await page.reload();
    await expect(page.getByText("Visited the new ovens.")).toBeVisible();
  });

  test("a question about a client waits in the message field until somebody sends it", async ({ page }) => {
    await signIn(page, "marcus", "/clients");
    await page.getByRole("main").getByRole("link", { name: "Harbor Dental Group" }).click();
    await page.getByRole("main").getByRole("button", { name: "Catch me up" }).click();
    const field = page.getByRole("textbox", { name: "Message to the assistant" });
    await expect(field).toBeFocused();
    await expect(field).toHaveValue(/Harbor Dental Group/);
    await page.getByRole("button", { name: "Send" }).click();
    await expect(page.getByText(/There are \d+ entries since/)).toBeVisible();
  });

  test("support sees the clients of the own team only, and cannot change them", async ({ page }) => {
    await signIn(page, "marcus", "/clients");
    const harbor = page.getByRole("main").getByRole("link", { name: "Harbor Dental Group" });
    await expect(harbor).toBeVisible();
    await expect(page.getByText("Summit Ridge Accounting")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "New client" })).toHaveCount(0);
    await harbor.click();
    await expect(page.getByRole("heading", { name: "Harbor Dental Group", level: 1 })).toBeVisible();
    await expect(page.getByRole("button", { name: "Edit", exact: true })).toHaveCount(0);
    // What a client pays is not for everybody.
    await expect(page.getByText("Monthly value")).toHaveCount(0);
  });
});

test.describe("Knowledge", () => {
  test("an article can be found at once, by those who may read it", async ({ page, browser }) => {
    const [title, word] = [unique("Coffee machine"), unique("Brewmatic").replace(" ", "")];
    await signIn(page, "priya", "/knowledge");
    await page.getByRole("button", { name: "Write an article" }).click();
    let dialog = page.getByRole("dialog");
    await dialog.getByLabel("Title").fill(title);
    await dialog
      .getByLabel("Text")
      .fill(`## Descaling\n\nThe ${word} needs descaling when the red lamp blinks.`);
    await dialog.getByRole("button", { name: "Save article" }).click();
    await expect(dialog).toHaveCount(0);
    await page.goto(`/knowledge?q=${encodeURIComponent(`When does the ${word} need descaling?`)}`);
    const passage = page
      .getByRole("main")
      .getByRole("link", { name: new RegExp(title) })
      .last();
    await expect(async () => {
      await page.reload();
      await expect(passage).toBeVisible({ timeout: 2_000 });
    }).toPass();

    const theirs = await (await browser.newContext()).newPage();
    await signIn(theirs, "marcus", `/knowledge?q=${word}`);
    await theirs
      .getByRole("main")
      .getByRole("link", { name: new RegExp(title) })
      .last()
      .click();
    await expect(theirs.getByRole("heading", { name: title, level: 1 })).toBeVisible();
    await expect(theirs.getByRole("button", { name: "More", exact: true })).toHaveCount(0);

    await passage.click();
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    dialog = page.getByRole("dialog");
    await dialog.getByLabel("Text").fill(`## Descaling\n\nThe ${word} descales itself now.`);
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toHaveCount(0);
    await expect(page.getByText(`The ${word} descales itself now.`)).toBeVisible({ timeout: 20_000 });
    // Whoever is reading it sees the new text, too.
    await expect(theirs.getByText(`The ${word} descales itself now.`)).toBeVisible();

    await page.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("menuitem", { name: "Title, and who can read it" }).click();
    await choose(page, dialog.getByLabel("Who can read it"), "Managers and administrators");
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toHaveCount(0);
    // The page that is already open does not show it any longer either.
    await expect(theirs.getByRole("heading", { name: title, level: 1 })).toHaveCount(0);
    await theirs.context().close();

    await page.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("menuitem", { name: "Delete" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
    await expect(page).toHaveURL(/\/knowledge$/);
  });

  test("files can be uploaded, but not every kind", async ({ page }) => {
    const name = unique("Elevator");
    await signIn(page, "priya", "/knowledge");
    await page.getByRole("button", { name: "Upload" }).click();
    const dialog = page.getByRole("dialog");
    const file = (fileName: string, text: string) => ({
      name: fileName,
      mimeType: "application/octet-stream",
      buffer: Buffer.from(text),
    });
    await dialog
      .getByLabel("Files")
      .setInputFiles([
        file(`${name}.md`, `# ${name}\n\nThe key for the elevator hangs behind the door.`),
        file("virus.exe", "MZ"),
        file("scan.pdf", "x".repeat(25 * 1024 * 1024 + 1)),
      ]);
    // Said before anything is sent, and the rest still goes.
    await expect(dialog.getByText("This file type is not supported.")).toBeVisible();
    await expect(dialog.getByText("Too large. Files can be at most 25 MB.")).toBeVisible();
    await dialog.getByRole("button", { name: "Upload" }).click();
    await expect(dialog.getByText("Uploaded")).toBeVisible();
    await expect(dialog.getByRole("button", { name: "Leave out virus.exe" })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("link", { name })).toBeVisible();
    await expect(page.getByRole("row", { name: new RegExp(`${name}.*Ready`, "s") })).toBeVisible({
      timeout: 20_000,
    });
  });
});

test.describe("Workflows", () => {
  test("starts, can be watched step by step, and leaves out what does not apply", async ({ page }) => {
    const name = unique("Alex Winter");
    await signIn(page, "marcus", "/workflows");
    await page
      .getByRole("listitem")
      .filter({ hasText: "Employee leaves a client" })
      .getByRole("button", { name: "Start" })
      .click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: "Start" }).click();
    await expect(dialog.getByText("This is needed.").first()).toBeVisible();
    await pick(page, dialog.getByLabel("Client"), "Cedar Row Realty");
    await dialog.getByLabel("Who leaves").fill(name);
    await dialog.getByLabel("Last day").fill("2030-05-31");
    await choose(page, dialog.getByLabel("Is there equipment to collect?"), "no");
    await dialog.getByRole("button", { name: "Start" }).click();

    await expect(page).toHaveURL(/\/workflows\/runs\//);
    await expect(page.getByText("Left out")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Employee leaves a client");
    // What was filled in, in the words of the form.
    await expect(page.getByRole("main").getByText("Is there equipment to collect?")).toBeVisible();
    await page
      .getByRole("main")
      .getByRole("link", { name: /^Task #\d+$/ })
      .first()
      .click();
    await expect(
      page.getByRole("heading", { name: `Disable the accounts of ${name}`, level: 1 }),
    ).toBeVisible();
  });

  test("support does not see the ones for managers", async ({ page }) => {
    await signIn(page, "marcus", "/workflows");
    await expect(page.getByText("Major incident").first()).toBeVisible();
    await expect(page.getByText("New client onboarding")).toHaveCount(0);
  });
});

test("the own account: name, time zone, notifications", async ({ page }) => {
  await signIn(page, "owen", "/account");
  const title = unique("Field Technician");
  await page.getByLabel("Job title").fill(title);
  await page.getByRole("button", { name: "Save" }).first().click();
  await expect(page.getByText(/Saved/).first()).toBeVisible();
  const comments = page.getByRole("switch", { name: "Somebody comments on my tasks" });
  const before = await comments.isChecked();
  await comments.click();
  await expect(comments).toBeChecked({ checked: !before });
  await page.reload();
  await expect(page.getByLabel("Job title")).toHaveValue(title);
  await expect(comments).toBeChecked({ checked: !before });
});
