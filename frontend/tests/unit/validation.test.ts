import { expect, test } from "vitest";

import { durationOf } from "@/lib/notify";
import { emailAddress, website } from "@/lib/validation";

const problemOf = (schema: typeof emailAddress | typeof website, text: string) =>
  schema.safeParse(text).error?.issues[0]?.message;

test("an address is explained when it cannot be right", () => {
  expect(emailAddress.parse("  dana@fernhollow.example ")).toBe("dana@fernhollow.example");
  expect(problemOf(emailAddress, "")).toBe("Please enter an email address.");
  expect(problemOf(emailAddress, "dana@fernhollow")).toMatch("It should be like");
  expect(problemOf(emailAddress, "dana")).toMatch("It should be like");
});

test("a website needs no https://", () => {
  expect(website.parse("harbor-dental.com")).toBe("https://harbor-dental.com");
  expect(website.parse(" http://old.example/a?b=1 ")).toBe("http://old.example/a?b=1");
  expect(website.parse("HTTPS://Shouting.example")).toBe("HTTPS://Shouting.example");
  expect(website.parse("")).toBe("");
  for (const wrong of ["harbor", "not an address", "harbor dental.com", "https://", "javascript:alert(1)"])
    expect(problemOf(website, wrong), wrong).toMatch("It should be like");
});

test("a message stays long enough to be read", () => {
  expect(durationOf("Saved.")).toBe(4_000);
  expect(durationOf("x".repeat(100))).toBe(10_500);
  expect(durationOf("Done", { action: { label: "Undo", onClick: () => undefined } })).toBe(9_000);
  expect(durationOf("Done", { description: "y".repeat(96) })).toBe(10_500);
});
