import { apiOf, ask, choose, expect, signIn, test, unique } from "./helpers";

/*
 * Several people work on the same things, and nobody works without a break. What somebody has written is
 * not lost, and it does not set back what a colleague has changed meanwhile.
 */

const UNREACHABLE = /^The server can’t be reached/;
const WARNING = "Somebody has saved something else since you began.";
const later = (milliseconds: number) => new Promise((resolve) => setTimeout(resolve, milliseconds));

test.describe("A task", () => {
  test("is changed by two people, and one of them looks at something else in between", async ({
    page,
    request,
  }) => {
    const title = unique("Move the scanner");
    const [dana, priya] = [await apiOf(request, "dana"), await apiOf(request, "priya")];
    const task = await dana("POST", "/tasks", { title, description: "It stands in room 2." });
    await signIn(page, "dana", `/tasks/${task.number}`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("What is it about?").fill(`${title} today`);
    await priya("PATCH", `/tasks/${task.id}`, { description: "It stands in room 12." });
    await expect(page.getByLabel("Details")).toHaveValue("It stands in room 12.");

    await page.getByRole("main").getByRole("link", { name: "Tasks" }).click();
    await expect(page.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();
    await page.goBack();
    await expect(page.getByText("You have not saved this the last time.")).toBeVisible();
    await expect(page.getByLabel("What is it about?")).toHaveValue(`${title} today`);
    await expect(page.getByText(WARNING)).toHaveCount(0);
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("heading", { name: `${title} today`, level: 1 })).toBeVisible();
    await expect(page.getByText("It stands in room 12.")).toBeVisible();

    // It has been saved, so there is nothing to come back to.
    await page.reload();
    await expect(page.getByRole("heading", { name: `${title} today`, level: 1 })).toBeVisible();
    await expect(page.getByLabel("What is it about?")).toHaveCount(0);
  });

  test("is described anew by two people at once", async ({ page, request }) => {
    const [dana, priya] = [await apiOf(request, "dana"), await apiOf(request, "priya")];
    const task = await dana("POST", "/tasks", { title: unique("Label the cables"), description: "All." });
    await signIn(page, "dana", `/tasks/${task.number}`);
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("Details").fill("Only the blue ones.");
    await priya("PATCH", `/tasks/${task.id}`, { description: "Only the red ones." });
    await expect(page.getByText(WARNING)).toBeVisible();
    await expect(page.getByLabel("Details")).toHaveValue("Only the blue ones.");
    await page.getByRole("button", { name: "Save" }).click();
    await expect(page.getByText("Only the blue ones.")).toBeVisible();
    await expect(page.getByText(WARNING)).toHaveCount(0);
  });

  test("gets a date that is typed slowly, and none of the dates on the way to it", async ({
    page,
    request,
  }) => {
    const dana = await apiOf(request, "dana");
    const task = await dana("POST", "/tasks", { title: unique("Count the cables"), due_on: "2030-12-24" });
    await signIn(page, "dana", `/tasks/${task.number}`);
    const due = page.getByLabel("Due", { exact: true });
    await due.focus();
    // Whether the day or the month comes first depends on the computer. Here it makes no difference.
    for (const part of ["05", "05", "2031"]) {
      await page.keyboard.type(part, { delay: 60 });
      await page.waitForTimeout(900);
    }
    await expect(due).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("status").filter({ hasText: "Saved" })).toBeVisible();
    // Half a date is none, and the one from before is back.
    await page.keyboard.press("Backspace");
    await expect(due).toHaveValue("");
    await due.blur();
    await expect(due).toHaveValue("2031-05-05");

    expect((await dana("GET", `/tasks/by-number/${task.number}`)).due_on).toBe("2031-05-05");
    const history = await dana("GET", `/activity?entity_type=task&entity_id=${task.id}`);
    expect(history.items).toHaveLength(2);
  });

  test("gets two comments in a row over a slow line", async ({ page, request }) => {
    const dana = await apiOf(request, "dana");
    const task = await dana("POST", "/tasks", { title: unique("Order a cable") });
    await signIn(page, "dana", `/tasks/${task.number}`);
    await page.route("**/comments", async (route) => {
      await later(1_000);
      await route.continue();
    });
    const field = page.getByLabel("Your comment", { exact: true });
    await field.fill("The part is here.");
    await field.press("ControlOrMeta+Enter");
    await field.pressSequentially("Who has the key?");
    await expect(page.getByText("Sending…")).toBeVisible();
    await expect(page.getByText("Sending…")).toHaveCount(0);
    await expect(page.getByText("The part is here.", { exact: true })).toHaveCount(1);
    await expect(field).toHaveValue("Who has the key?");

    // If it cannot be sent, the text comes back.
    await page.unrouteAll();
    await page.route("**/comments", (route) => route.abort());
    await field.press("ControlOrMeta+Enter");
    await expect(page.getByText(UNREACHABLE).first()).toBeVisible();
    await expect(field).toHaveValue("Who has the key?");

    // While somebody corrects a comment, a wrong key costs nothing.
    await page.getByRole("button", { name: "Edit your comment" }).click();
    const corrected = page.getByLabel("Your comment, corrected");
    await corrected.fill("The part is not here.");
    await corrected.press("Escape");
    await expect(corrected).toHaveValue("The part is not here.");
    await page.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(page.getByText("The part is here.", { exact: true })).toBeVisible();
  });
});

test.describe("A document", () => {
  test("that a colleague has hidden stays hidden, whatever else is changed", async ({ page, request }) => {
    const title = unique("Door codes");
    const [priya, morgan] = [await apiOf(request, "priya"), await apiOf(request, "morgan")];
    const article = await priya("POST", "/knowledge/articles", { title, text: "The back door is 4711." });
    await signIn(page, "priya", `/knowledge/${article.id}`);
    await page.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("menuitem", { name: "Title, and who can read it" }).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByLabel("Who can read it")).toContainText("Everybody");
    await morgan("PATCH", `/knowledge/${article.id}`, { min_role: "manager" });
    await dialog.getByLabel("Title").fill(`${title} in Harbor Street`);
    await expect(dialog.getByText(WARNING)).toHaveCount(0);
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(page.getByRole("heading", { name: `${title} in Harbor Street`, level: 1 })).toBeVisible();
    expect((await morgan("GET", `/knowledge/${article.id}`)).min_role).toBe("manager");

    // Who changes the same thing is told.
    await page.getByRole("button", { name: "More", exact: true }).click();
    await page.getByRole("menuitem", { name: "Title, and who can read it" }).click();
    await dialog.getByLabel("Title").fill(`${title} in Pine Street`);
    await morgan("PATCH", `/knowledge/${article.id}`, { title });
    await expect(dialog.getByText(WARNING)).toBeVisible();
    await priya("DELETE", `/knowledge/${article.id}`);
  });

  test("that two people write at is only replaced knowingly", async ({ page, request }) => {
    const title = unique("Reset the router");
    const [priya, morgan] = [await apiOf(request, "priya"), await apiOf(request, "morgan")];
    const article = await priya("POST", "/knowledge/articles", { title, text: "Pull the plug." });
    const path = `/knowledge/${article.id}/text`;
    const colleagueWrites = async (text: string) =>
      morgan("PUT", path, { title, text, basis: (await morgan("GET", path)).basis });
    await signIn(page, "priya", `/knowledge/${article.id}`);
    const edit = page.getByRole("button", { name: "Edit", exact: true });
    const dialog = page.getByRole("dialog");
    await edit.click();
    await dialog.getByLabel("Text").fill("Hold the button for ten seconds.");
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);
    await colleagueWrites("Call the provider first.");
    await edit.click();
    await expect(dialog.getByText("You have not saved this the last time.")).toBeVisible();
    await expect(dialog.getByText(WARNING)).toBeVisible();
    await expect(dialog.getByLabel("Text")).toHaveValue("Hold the button for ten seconds.");
    await dialog.getByRole("button", { name: "Cancel" }).click();

    await edit.click();
    await expect(dialog.getByLabel("Text")).toHaveValue(/Call the provider first\.$/);
    // As long as nothing is written, the form follows. Then it says so.
    await colleagueWrites("Call the provider.");
    await expect(dialog.getByLabel("Text")).toHaveValue(/Call the provider\.$/);
    await dialog.getByLabel("Text").fill("Call the provider. Then pull the plug.");
    await colleagueWrites("Do not pull the plug.");
    await expect(dialog.getByText(WARNING)).toBeVisible();
    await dialog.getByRole("button", { name: "Save" }).click();
    await expect(dialog).toHaveCount(0);
    expect((await priya("GET", path)).text).toContain("Then pull the plug.");
    await priya("DELETE", `/knowledge/${article.id}`);
  });

  test("that is written for managers is still for managers after a break", async ({ page }) => {
    await signIn(page, "priya", "/knowledge");
    const write = page.getByRole("button", { name: "Write an article" });
    const dialog = page.getByRole("dialog");
    await write.click();
    await dialog.getByLabel("Title").fill("Salaries");
    await choose(page, dialog.getByLabel("Who can read it"), "Managers and administrators");
    await page.keyboard.press("Escape");
    await expect(dialog).toHaveCount(0);

    await write.click();
    await expect(dialog.getByLabel("Title")).toHaveValue("Salaries");
    await expect(dialog.getByLabel("Who can read it")).toContainText("Managers and administrators");
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await write.click();
    await expect(dialog.getByLabel("Title")).toHaveValue("");
    await expect(dialog.getByLabel("Who can read it")).toContainText("Everybody");
  });
});

test("a client whom two managers change at once", async ({ page, request }) => {
  const [priya, morgan] = [await apiOf(request, "priya"), await apiOf(request, "morgan")];
  const { teams } = await priya("GET", "/auth/me");
  const name = unique("Pine Street Books");
  const client = await priya("POST", "/clients", { name, team_id: teams[0].id, plan: "Basic" });
  await signIn(page, "priya", `/clients/${client.id}`);
  await page.getByRole("button", { name: "Edit", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Location").fill("Portland, ME");
  await morgan("PATCH", `/clients/${client.id}`, { plan: "Managed Plus" });
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);
  const now = await morgan("GET", `/clients/${client.id}`);
  expect([now.location, now.plan]).toEqual(["Portland, ME", "Managed Plus"]);

  await page.getByRole("button", { name: "Edit", exact: true }).click();
  await dialog.getByLabel("Location").fill("Portland");
  await morgan("PATCH", `/clients/${client.id}`, { location: "Bath, ME" });
  await expect(dialog.getByText(WARNING)).toBeVisible();
  await dialog.getByLabel("Location").fill("Bath, ME");
  await expect(dialog.getByText(WARNING)).toHaveCount(0);
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await priya("PATCH", `/clients/${client.id}`, { status: "ended" });
});

test.describe("A workflow that two administrators have open", () => {
  const steps = [{ type: "create_task", name: "Prepare it", title: "Prepare a laptop" }];
  for (const isLive of [true, false]) {
    test(
      isLive ? "tells them so" : "tells them so at the latest when they save",
      async ({ page, request }) => {
        const morgan = await apiOf(request, "morgan");
        const name = unique("Lend a laptop");
        const workflow = await morgan("POST", "/admin/workflows", { name, steps });
        const path = `/admin/workflows/${workflow.id}`;
        // Some company networks do not let these connections through.
        if (!isLive) await page.routeWebSocket(/\/live/, () => undefined);
        await signIn(page, "morgan", path);
        const purpose = page.getByLabel("What it is good for");
        await purpose.fill("For visitors.");
        await morgan("PUT", path, { name, steps, description: "For everybody.", basis: workflow.basis });
        const save = page.getByRole("button", { name: "Save" });
        if (!isLive) {
          await save.click();
          expect((await morgan("GET", path)).description).toBe("For everybody.");
        }
        await expect(page.getByText(WARNING)).toBeVisible();
        await expect(purpose).toHaveValue("For visitors.");

        await save.click();
        await expect(page.getByText("Saved. It can be started now.")).toBeVisible();
        await expect(page.getByText(WARNING)).toHaveCount(0);
        expect((await morgan("GET", path)).description).toBe("For visitors.");
        await morgan("DELETE", path);
      },
    );
  }
});

test("a list whose last part has become empty shows the one before", async ({ page }) => {
  await signIn(page, "morgan", "/admin/audit?days=90&offset=100000");
  const pager = page.getByRole("navigation", { name: "Parts of the list" });
  await expect(pager).toContainText(/\d+–([\d,]+) of \1/);
  await expect(page.getByRole("main").getByRole("table").getByRole("row").nth(1)).toBeVisible();
  await expect(page).not.toHaveURL(/offset=100000/);
});

test("what never reached the assistant is still there", async ({ page, context }) => {
  const title = unique("Offline");
  await signIn(page, "dana");
  await ask(page, `Create a ticket for Harbor Dental: ${title}`);
  const approve = page.getByRole("button", { name: "Approve" });
  await expect(approve).toBeVisible();
  await expect(page.getByRole("button", { name: "Send" })).toBeVisible();

  await context.setOffline(true);
  await approve.click();
  await expect(page.getByText(UNREACHABLE).first()).toBeVisible();
  // The question is open again, and there is nothing that the server could repeat.
  await expect(approve).toBeVisible();
  await expect(page.getByRole("button", { name: "Try again", exact: true })).toHaveCount(0);
  await ask(page, "What is overdue?");
  await expect(page.getByRole("textbox", { name: "Message to the assistant" })).toHaveValue(
    "What is overdue?",
  );

  await context.setOffline(false);
  await approve.click();
  await expect(page.getByText(/Done. I created/)).toBeVisible();
});
