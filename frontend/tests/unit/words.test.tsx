import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import type { ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import { describe, expect, it, test } from "vitest";

import { english, speaker, type Text } from "@/lib/speak";
import { ru } from "@/lib/words/ru";
import { uz } from "@/lib/words/uz";

const russian = speaker("ru", ru);
const uzbek = speaker("uz", uz);

/** The English text, without the word that only tells apart equal ones. */
const inEnglish = (key: string) => key.replace(/^\w+::/, "");
const names = (text: string) => (text.match(/\{\w+\}|<\/?\w+>/g) ?? []).sort().join(" ");
const without = (text: string) => text.replace(/<\/?\w+>|\{\w+\}/g, "");

/** What does not fit, with the text, so that a failure says at once what to correct. */
const wrong = (words: Record<string, string>, isRight: (said: string, key: string) => boolean) =>
  Object.entries(words).filter(([key, said]) => !isRight(said, key));

describe.each([
  ["Russian", ru as Record<string, string>, 3],
  ["Uzbek", uz as Record<string, string>, 1],
])("the %s texts", (_, words, count) => {
  it("are the same ones", () => {
    expect(Object.keys(words).sort()).toEqual(Object.keys(ru).sort());
    expect(wrong(words, (said) => said.trim() !== "")).toEqual([]);
  });

  it("have a form for every number, and every form has the same names in it", () => {
    const isRight = (said: string, key: string) => {
      const [forms, originals] = [said.split(" | "), inEnglish(key).split(" | ")];
      const isCounted = originals.length > 1 || (count > 1 && forms.length > 1);
      return (
        forms.length === (isCounted ? count : 1) &&
        (!isCounted || key.includes("{count}")) &&
        forms.every((form) => names(form) === names(originals[0]!))
      );
    };
    expect(wrong(words, isRight)).toEqual([]);
  });

  it("end like the English ones", () => {
    const end = (text: string) => /[.:?!…]?$/.exec(text.split(" | ")[0]!)![0];
    // A question where English has a request.
    const isRight = (said: string, key: string) => key === "Catch me up" || end(said) === end(inEnglish(key));
    expect(wrong(words, isRight)).toEqual([]);
  });
});

/** Everything in the code of the pages, piece by piece. */
function readCode(read: (node: ts.Node, file: string) => void) {
  const root = path.join(import.meta.dirname, "../..");
  for (const folder of ["app", "components", "lib"])
    for (const name of readdirSync(path.join(root, folder), { recursive: true, encoding: "utf8" })) {
      if (!/\.tsx?$/.test(name) || name.startsWith("words/")) continue;
      const file = path.join(folder, name);
      const code = readFileSync(path.join(root, file), "utf8");
      const visit = (node: ts.Node) => {
        read(node, file);
        ts.forEachChild(node, visit);
      };
      visit(ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true));
    }
}

test("there is no text that nobody needs", () => {
  const inCode = new Set<string>();
  readCode((node) => ts.isStringLiteralLike(node) && inCode.add(node.text));
  expect(Object.keys(ru).filter((text) => !inCode.has(text))).toEqual([]);
});

test("nothing on a page is only there in English", () => {
  const forPeople = /^(aria-(label|description|roledescription|valuetext)|title|placeholder|alt|label|hint)$/;
  // The name of the application, and examples of what somebody can write.
  const same = ["Ops Assistant", "company.com", "Managed Plus", "https://", "name"];
  const isWords = (text: string) => /[a-z]{2}/i.test(text) && !same.includes(text.trim());
  const forgotten: string[] = [];
  readCode((node, file) => {
    // <b>Words</b>, and label="Words" unless the component translates it itself.
    const said = ts.isJsxText(node)
      ? node.text
      : ts.isJsxAttribute(node) && forPeople.test(node.name.getText())
        ? node.initializer && ts.isStringLiteral(node.initializer) && !(node.initializer.text in ru)
          ? node.initializer.text
          : ""
        : "";
    if (isWords(said)) forgotten.push(`${file}: ${said.trim()}`);
  });
  expect(forgotten).toEqual([]);
});

test("every language has its own quotation marks and letters", () => {
  expect(wrong(ru, (said) => !/["'`“”‘’]/.test(said))).toEqual([]);
  expect(wrong(uz, (said) => !/["'`«»ʻʼ]/.test(said))).toEqual([]);
  // o‘ and g‘ are letters of their own. The other apostrophe stands within a word: ma’lumot.
  expect(wrong(uz, (said) => !/[^oOgG]‘|[oOgG]’/.test(said))).toEqual([]);
  expect(wrong(uz, (said) => !/[а-яё]/i.test(said))).toEqual([]);
  // A Latin letter in a Russian word looks right and is not found by a search.
  expect(wrong(ru, (said) => !/[а-яё][a-z]|[a-z][а-яё]/i.test(without(said)))).toEqual([]);
});

test("every number has the right form", () => {
  const tasks = (count: number) => russian("{count} task | {count} tasks", { count });
  expect([1, 2, 5, 11, 12, 21, 22, 25, 111, 0].map(tasks)).toEqual([
    "1 задача",
    "2 задачи",
    "5 задач",
    "11 задач",
    "12 задач",
    "21 задача",
    "22 задачи",
    "25 задач",
    "111 задач",
    "0 задач",
  ]);
  expect([1, 5].map((count) => uzbek("{count} task | {count} tasks", { count }))).toEqual([
    "1 ta vazifa",
    "5 ta vazifa",
  ]);
});

test("a text can have a form only where the language needs one", () => {
  expect(english("{count} urgent", { count: 3 })).toBe("3 urgent");
  expect(russian("{count} urgent", { count: 1 })).toBe("1 срочная");
  expect(russian("{count} urgent", { count: 3 })).toBe("3 срочные");
});

test("what is before the colons is not said", () => {
  expect(english("task::Open")).toBe("Open");
  expect([russian("task::Open"), russian("button::Open")]).toEqual(["Открыта", "Открыть"]);
});

test("a text that is not known is said in English", () => {
  expect(speaker("ru", {})("New task")).toBe("New task");
});

test("what people have written stays as it is", () => {
  const title = "{count} | $& </b>";
  expect(russian("Not sent: “{text}”", { text: title })).toBe(`Не отправлено: «${title}»`);
  expect(renderToStaticMarkup(<>{russian.rich("For {email}.", { email: "<i>x</i>" })}</>)).toBe(
    "Для &lt;i&gt;x&lt;/i&gt;.",
  );
});

test("parts of a text can be more than text", () => {
  const text: Text = "There is no team yet. <link>Create one first</link>";
  const link = (words: ReactNode) => <a href="#teams">{words}</a>;
  expect(renderToStaticMarkup(<>{english.rich(text, { link })}</>)).toBe(
    'There is no team yet. <a href="#teams">Create one first</a>',
  );
  expect(renderToStaticMarkup(<>{uzbek.rich(text, { link })}</>)).toBe(
    'Hali jamoa yo‘q. <a href="#teams">Avval jamoa yarating</a>',
  );
});
