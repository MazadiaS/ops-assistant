import { demoPassword, emailOf, expect, signIn, test } from "./helpers";

test("a wrong password says so, the right one leads to where somebody wanted to go", async ({ page }) => {
  await page.goto("/tasks?due=overdue");
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByLabel("Email").fill(emailOf("marcus"));
  await page.getByLabel("Password").fill("not the password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Wrong email or password.")).toBeVisible();
  await expect(page.getByLabel("Password")).toHaveValue("");

  await page.getByLabel("Password").fill(demoPassword());
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/tasks\?due=overdue$/);
  await expect(page.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();
});

test("stays signed in after a reload, and signing out ends it", async ({ page }) => {
  await signIn(page, "marcus");
  await page.reload();
  await page.reload();
  await page.getByRole("button", { name: /Marcus Oyelaran/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("button", { name: "Sign in" })).toBeEnabled();
  await page.goto("/clients");
  await expect(page).toHaveURL(/\/login\?next=/);
});

test("signing out in one tab ends the others, too", async ({ page, context }) => {
  await signIn(page, "dana");
  const other = await context.newPage();
  await other.goto("/tasks");
  await expect(other.getByRole("heading", { name: "Tasks", level: 1 })).toBeVisible();
  await page.getByRole("button", { name: /Dana Whitfield/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(other).toHaveURL(/\/login$/);
  // The next person at this computer finds nothing by going back.
  await other.goBack();
  await expect(other).toHaveURL(/\/login/);
  await expect(other.getByRole("button", { name: "Sign in" })).toBeVisible();
});

test("the administration is only for administrators", async ({ page }) => {
  await signIn(page, "priya", "/admin");
  await expect(page.getByText("Only administrators can open this page")).toBeVisible();
  await expect(page.getByRole("link", { name: "Audit log" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Administration" })).toHaveCount(0);
});

test("no page can be put into a frame, and scripts from elsewhere are refused", async ({ page }) => {
  const answer = await page.goto("/login");
  const policy = answer!.headers()["content-security-policy"] ?? "";
  expect(policy).toContain("frame-ancestors 'none'");
  expect(policy).toMatch(/script-src [^;]*'nonce-/);
  expect(policy).not.toMatch(/script-src [^;]*'unsafe-inline'/);
});

test("a link that is made up does not open anything", async ({ page }) => {
  await page.goto("/login?next=https://example.com/");
  await page.getByLabel("Email").fill(emailOf("hana"));
  await page.getByLabel("Password").fill(demoPassword());
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole("textbox")).toBeVisible();

  await page.goto("/invite/this-is-not-a-real-invitation-at-all");
  await expect(page.getByText("This link does not work anymore")).toBeVisible();
});
