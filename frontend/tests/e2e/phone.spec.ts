import { ask, expect, signIn, test, unique } from "./helpers";

test("the navigation opens, stays open, and closes when somebody goes somewhere", async ({ page }) => {
  await signIn(page, "marcus");
  await page.getByRole("button", { name: "Open the navigation" }).click();
  const drawer = page.getByRole("dialog");
  await expect(drawer.getByRole("link", { name: "Workflows" })).toBeVisible();
  await page.waitForTimeout(600);
  await expect(drawer).toBeVisible();
  await drawer.getByRole("link", { name: "Workflows" }).click();
  await expect(page.getByRole("heading", { name: "Workflows", level: 1 })).toBeVisible();
  await expect(drawer).toHaveCount(0);
});

test("a chat with an approval works with a thumb", async ({ page }) => {
  await signIn(page, "marcus");
  await ask(page, `Create a ticket for Cedar Row: ${unique("Phone does not ring")}`);
  await page.getByRole("button", { name: "Approve" }).tap();
  await expect(page.getByText(/Done. I created/)).toBeVisible();
  await expect(page.getByText(/Done. I created/)).toBeInViewport();
  await expect(page.getByRole("textbox", { name: "Message to the assistant" })).toBeInViewport({ ratio: 1 });
});

test("news and further filters are within reach, and out of the way", async ({ page }) => {
  await signIn(page, "marcus", "/tasks");
  await page
    .getByRole("banner")
    .getByRole("button", { name: /^Notifications/ })
    .tap();
  await expect(page.getByRole("dialog").or(page.getByRole("menu")).first()).toBeVisible();
  await page.keyboard.press("Escape");

  const priority = page.getByRole("combobox", { name: "Priority" });
  await expect(priority).toHaveCount(0);
  await page.getByRole("button", { name: "Filters" }).tap();
  await priority.tap();
  await page.getByRole("option", { name: "Urgent" }).tap();
  await expect(page).toHaveURL(/priority=urgent/);
  await page.getByRole("button", { name: "Filters" }).tap();
  await expect(priority).toHaveCount(0);
  // Folded away, but nobody wonders why there are so few tasks.
  await expect(page.getByRole("button", { name: "Filters (1)" })).toBeVisible();
});

test("Enter begins a new line, because there is a key to send", async ({ page }) => {
  await signIn(page, "marcus");
  const field = page.getByRole("textbox", { name: "Message to the assistant" });
  await field.fill("First line");
  await field.press("Enter");
  await field.pressSequentially("Second line");
  await expect(field).toHaveValue("First line\nSecond line");
});

test("the keys at the bottom lead to the pages, and keys are large enough", async ({ page }) => {
  await signIn(page, "marcus");
  const keys = page.getByRole("navigation", { name: "Most used pages" });
  for (const [name, heading] of [
    ["Tasks", "Tasks"],
    ["Clients", "Clients"],
    ["Knowledge", "Knowledge"],
    ["Talk", "Talk with the assistant"],
  ] as const) {
    await keys.getByRole("link", { name }).tap();
    await expect(page.getByRole("heading", { name: heading, level: 1 })).toBeVisible();
  }
  for (const link of await keys.getByRole("link").all())
    expect((await link.boundingBox())!.height).toBeGreaterThanOrEqual(44);
});
