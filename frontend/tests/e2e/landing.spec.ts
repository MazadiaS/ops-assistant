import { check, checkTranslated, expect, signIn, SPEAK, test } from "./helpers";

const LANGUAGES = [
  { language: "en", locale: "en-US", title: /It does the work/, name: "English" },
  { language: "ru", locale: "ru-RU", title: /Он делает работу/, name: "Русский" },
  { language: "uz", locale: "uz-UZ", title: /Ishni u bajaradi/, name: "O‘zbekcha" },
] as const;

for (const { language, locale, title } of LANGUAGES) {
  const t = SPEAK[language];

  test.describe(`in ${language}`, () => {
    test.use({ locale });

    test("visitors find it in the language of their browser", async ({ page }) => {
      await page.goto("/");
      await expect(page).toHaveURL(/:\d+\/$|[a-z]\/$/);
      await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("lang", language);
      await check(page);
      await page
        .getByRole("banner")
        .getByRole("link", { name: t("Sign in") })
        .click();
      await expect(page).toHaveURL(/\/login$/);
      await expect(page.getByRole("heading", { level: 1, name: t("Sign in") })).toBeVisible();
      await checkTranslated(page, t);
    });

    test("dark, on a small phone", async ({ page }) => {
      await page.emulateMedia({ colorScheme: "dark" });
      await page.setViewportSize({ width: 360, height: 740 });
      await page.goto(`/${language}`);
      await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
      await check(page);
    });

    test("every picture arrives", async ({ page }) => {
      await page.goto(`/${language}`);
      const pictures = page.locator("picture:visible img");
      await expect(pictures).toHaveCount(3);
      for (const picture of await pictures.all()) {
        await picture.scrollIntoViewIfNeeded();
        await expect(picture).toHaveJSProperty("complete", true);
        const [shape, promised] = await picture.evaluate((image: HTMLImageElement) => [
          image.naturalWidth / image.naturalHeight,
          Number(image.getAttribute("width")) / Number(image.getAttribute("height")),
        ]);
        // Otherwise the page jumps when the picture arrives, or shows it squeezed.
        expect(shape).toBeCloseTo(promised!, 2);
        expect(await picture.getAttribute("alt")).toBeTruthy();
      }
    });
  });
}

test("the language can be changed, and going back works", async ({ page }) => {
  await page.goto("/en");
  for (const { language, title, name } of [LANGUAGES[1], LANGUAGES[2]]) {
    await page.getByRole("navigation").getByRole("link", { name }).click();
    await expect(page).toHaveURL(new RegExp(`/${language}$`));
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("lang", language);
    await expect(page.getByRole("navigation").locator("[aria-current=page]")).toHaveText(new RegExp(name));
  }
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1, name: LANGUAGES[1].title })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("lang", "ru");
});

test("the visitor decides, with the keyboard too, and nothing plays unasked", async ({ page }) => {
  const sounds: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith(".mp3")) sounds.push(request.url());
  });
  await page.goto("/en");
  const conversation = page.getByRole("region", { name: "A recorded conversation" });
  await expect(conversation.getByText("Waiting for you")).toBeVisible();

  await conversation.getByRole("button", { name: "Approve" }).press("Enter");
  await expect(conversation.getByText("Created #1036").first()).toBeVisible();
  await expect(conversation.getByRole("button", { name: "Approve" })).toHaveCount(0);
  const again = conversation.getByRole("button", { name: "Start over" });
  await expect(again).toBeFocused();
  await expect(conversation.getByRole("status")).toContainText("I opened urgent ticket ten thirty-six");
  await expect(conversation.getByText("Done")).toBeVisible();

  await again.press("Enter");
  await expect(conversation.getByText("Waiting for you")).toBeVisible();
  await conversation.getByRole("button", { name: "Decline" }).press("Enter");
  await expect(conversation.getByText("Declined. Nothing was created.").first()).toBeVisible();
  await expect(conversation.getByText("Created #1036")).toHaveCount(0);
  expect(sounds).toEqual([]);
});

test("the recording can be heard, stopped, and answered in the middle", async ({ page }) => {
  await page.goto("/en");
  const conversation = page.getByRole("region", { name: "A recorded conversation" });
  const arrives = (part: string) =>
    page.waitForResponse((answer) => answer.url().endsWith(`/landing/${part}.mp3`) && answer.ok());

  await Promise.all([arrives("asking"), conversation.getByRole("button", { name: /Hear it/ }).click()]);
  await expect(conversation.getByText("Hears you")).toBeVisible();
  // The card is not there yet, also not for a screen reader.
  await expect(conversation.getByRole("button", { name: "Approve" })).toHaveCount(0);

  await conversation.getByRole("button", { name: "Stop" }).click();
  await expect(conversation.getByText("Waiting for you")).toBeVisible();
  await expect(conversation.getByRole("button", { name: /Hear it/ })).toBeVisible();

  // From here on it takes as long as the recording, and longer if the computer has much to do.
  const patient = { timeout: 20_000 };
  await conversation.getByRole("button", { name: /Hear it/ }).click();
  await expect(conversation.getByText("Thinking…")).toBeVisible(patient);
  await expect(conversation.getByText("Harbor Dental Group: 3 unfinished tasks")).toBeVisible();
  const approve = conversation.getByRole("button", { name: "Approve" });
  await Promise.all([arrives("approved"), approve.click()]);
  await expect(conversation.getByText("Created #1036").first()).toBeVisible();
  await expect(conversation.getByText("Speaking")).toBeVisible();
});

test("whoever is signed in gets to work, and can look at it all the same", async ({ page }) => {
  await signIn(page, "hana");
  await page.goto("/");
  await expect(page).toHaveURL(/\/chat$/);
  await page.goto("/ru");
  await expect(page.getByRole("heading", { level: 1, name: /Он делает работу/ })).toBeVisible();
  await page.getByRole("banner").getByRole("link", { name: "Открыть ассистента" }).click();
  await expect(page).toHaveURL(/\/chat$/);
  await expect(page.getByRole("heading", { level: 1, name: "Чем помочь, Hana?" })).toBeVisible();
  await checkTranslated(page, SPEAK.ru);
  // Another word in this place is no language.
  expect((await page.goto("/fr"))!.status()).toBe(404);
});

test("search engines and messengers get what they need, for this page only", async ({ page, request }) => {
  await page.goto("/uz");
  const content = (selector: string) => page.locator(selector).getAttribute("content");
  await expect(page).toHaveTitle(/^Ops Assistant: ishni u bajaradi/);
  expect(await content('meta[name="robots"]')).toBe("index, follow");
  const { origin } = new URL(page.url());
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute("href", `${origin}/uz`);
  const others = page.locator('link[rel="alternate"][hreflang]');
  expect(await others.evaluateAll((all) => all.map((one) => one.getAttribute("hreflang")).sort())).toEqual([
    "en",
    "ru",
    "uz",
    "x-default",
  ]);
  const preview = await request.get((await content('meta[property="og:image"]'))!);
  expect(preview.headers()["content-type"]).toBe("image/png");

  // Safari only plays sound from servers that also send a part of it.
  const part = await request.get("/landing/asking.mp3", { headers: { Range: "bytes=0-99" } });
  expect(part.status()).toBe(206);
  expect(part.headers()["content-type"]).toBe("audio/mpeg");
  expect((await part.body()).length).toBe(100);

  await page.goto("/login");
  expect(await content('meta[name="robots"]')).toBe("noindex");
  // Whoever has read the start page in Uzbek goes on in Uzbek, and also finds the way back.
  await expect(page.getByRole("heading", { level: 1, name: SPEAK.uz("Sign in") })).toBeVisible();
  await page.getByRole("link", { name: "Ops Assistant" }).click();
  await expect(page.getByRole("heading", { level: 1, name: /Ishni u bajaradi/ })).toBeVisible();
});
