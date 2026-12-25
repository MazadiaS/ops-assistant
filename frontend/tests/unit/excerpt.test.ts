import { expect, test } from "vitest";

import { excerpt, plainText, wordsOf } from "@/lib/excerpt";

const marked = (text: string, question: string) =>
  excerpt(text, wordsOf(question))
    .filter(({ isMarked }) => isMarked)
    .map(({ text: word }) => word);

test("a question comes down to the words it is about", () => {
  expect(wordsOf("How do we unlock an account, and who may unlock it?")).toEqual(["unlock", "account"]);
  expect(wordsOf("What is this?")).toEqual([]);
  expect(wordsOf("VPN für Müller")).toEqual(["vpn", "für", "müller"]);
  expect(wordsOf("Как сбросить пароль от принтера?")).toEqual(["сбросить", "пароль", "принтера"]);
  expect(wordsOf("Printer parolini qanday tiklash kerak?")).toEqual(["printer", "parolini", "tiklash"]);
});

test("words are found with another ending, and short ones only by themselves", () => {
  expect(marked("Unlocking accounts: the Account is locked.", "unlock accounts")).toEqual([
    "Unlocking",
    "accounts",
    "Account",
  ]);
  expect(marked("The AD address of an adult: ad.", "AD")).toEqual(["AD", "ad"]);
  expect(marked("The process is processed.", "process")).toEqual(["process", "processed"]);
  expect(marked("Пароли меняют раз в год. Новый пароль для принтеров.", "пароля принтера")).toEqual([
    "Пароли",
    "пароль",
    "принтеров",
  ]);
});

test("nothing that somebody types can break the search", () => {
  expect(marked("Costs (all) are $5.", "costs (all) $5 [x] *")).toEqual(["Costs", "all"]);
  expect(excerpt("Some text", wordsOf("what is it?"))).toEqual([{ text: "Some text", isMarked: false }]);
  expect(excerpt("", ["word"])).toEqual([]);
});

test("the extract begins near the first word, at the beginning of a word", () => {
  const text = `${"Lorem ipsum dolor sit amet. ".repeat(20)}The printer hums. ${"More text. ".repeat(50)}`;
  const pieces = excerpt(text, ["printer"]);
  const shown = pieces.map((piece) => piece.text).join("");
  expect(shown.indexOf("printer")).toBeLessThan(80);
  expect(shown).toMatch(/^… (Lorem|ipsum|dolor|sit|amet\.) /);
  expect(shown.length).toBeLessThanOrEqual(402);
  expect(pieces.filter(({ isMarked }) => isMarked)).toHaveLength(1);
});

test("the signs of Markdown are left out", () => {
  const text =
    "## Steps\n1. Open **Settings**\n- See [the guide](/knowledge/x)\n\n| a | b |\n|---|---|\n| 1 | 2 |";
  expect(plainText(text)).toBe("Open Settings See the guide a b 1 2");
});
