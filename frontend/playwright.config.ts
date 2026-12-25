import { defineConfig, devices } from "@playwright/test";

/**
 * The tests use the application like people do, with the demo company in the database.
 * They run against whatever is at E2E_BASE_URL, by default the complete stack in Docker.
 */
const baseURL = process.env.E2E_BASE_URL ?? "http://localhost:8090";

/** These change something for the whole company, so nothing else may run at the same time. */
const COMPANY = /company\.spec\.ts/;
const VOICE = /voice\.spec\.ts/;
const PHONE = /phone\.spec\.ts/;
const MOST_IMPORTANT = /(auth|chat|landing|languages)\.spec\.ts/;

export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : 4,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL,
    // For a server that is being set up and has no real certificate yet.
    ignoreHTTPSErrors: Boolean(process.env.E2E_ANY_CERTIFICATE),
    locale: "en-US",
    timezoneId: "America/New_York",
    // A click on something that is not there should not use up the time of the whole test.
    actionTimeout: 10_000,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    {
      name: "desktop",
      testIgnore: [COMPANY, VOICE, PHONE],
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } },
    },
    { name: "phone", testMatch: PHONE, use: devices["Pixel 7"] },
    // In the other browsers, the most important paths are enough.
    { name: "safari", testMatch: MOST_IMPORTANT, use: devices["Desktop Safari"] },
    { name: "firefox", testMatch: MOST_IMPORTANT, use: devices["Desktop Firefox"] },
    {
      name: "company",
      testMatch: COMPANY,
      dependencies: ["desktop", "phone", "safari", "firefox"],
      fullyParallel: false,
      use: devices["Desktop Chrome"],
    },
    // Needs a speech server, and real time: people cannot talk faster in a test either.
    ...(process.env.E2E_VOICE
      ? [{ name: "voice", testMatch: VOICE, fullyParallel: false, use: devices["Desktop Chrome"] }]
      : []),
  ],
});
