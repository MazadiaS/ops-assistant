import { createElement, Fragment, type ReactNode } from "react";

import { formatsFor, type Formats } from "@/lib/format";
import type { Language } from "@/lib/languages";
import type { ru } from "@/lib/words/ru";

/*
 * What the pages say, in the language of the person who reads them.
 *
 * The code says everything in English, and this text is the key to the translations in lib/words:
 *
 *   t("New task")
 *   t("Assigned to {name}", { name })
 *   t("{count} task | {count} tasks", { count })     every language chooses the form that this number needs
 *   t("status::Open")                                what is before "::" only tells apart equal words
 *   t.rich("Read <link>the guide</link>.", { link: (words) => <a href="/guide">{words}</a> })
 *
 * TypeScript knows them all: a text without a translation is an error, and so is a value that is missing.
 * What people have written themselves is never translated. What the server says comes translated already.
 */

/** Every text that is on a page. */
export type Text = keyof typeof ru;
/** Those that need nothing filled in, such as the label of a field. */
export type Plain = { [T in Text]: [Names<T> | Tags<T>] extends [never] ? T : never }[Text];
export type Words = Partial<Record<Text, string>>;

type Names<T extends string> =
  | (T extends `${string}{${infer Name}}${infer Rest}` ? Name | Names<Rest> : never)
  | (T extends `${string} | ${string}` ? "count" : never);
type Tags<T extends string> = T extends `${string}<${infer Name}>${infer Rest}`
  ? (Name extends `/${string}` ? never : Name) | Tags<Rest>
  : never;

type Values<Name extends string, Value> = { [N in Name]: N extends "count" ? number : Value };
type Given<T extends string> = [Names<T>] extends [never] ? [] : [values: Values<Names<T>, string | number>];

export type Say = <T extends Text>(text: T, ...values: Given<T>) => string;

export type Speak = Say &
  Formats & {
    language: Language;
    /** With parts that are more than text. A part in <angle brackets> is a function that gets its words. */
    rich: <T extends Text>(
      text: T,
      parts: Values<Names<T>, ReactNode> & { [Tag in Tags<T>]: (words: ReactNode) => ReactNode },
    ) => ReactNode;
  };

/** Which form a number needs: 1 задача, 2 задачи, 5 задач. Uzbek has only one: 1 ta vazifa, 5 ta vazifa. */
function formOf(count: number, language: Language): number {
  if (language === "uz") return 0;
  if (language === "en") return count === 1 ? 0 : 1;
  // "1,5 задачи"
  if (!Number.isInteger(count)) return 1;
  const [ones, tens] = [Math.abs(count) % 10, Math.abs(count) % 100];
  if (ones === 1 && tens !== 11) return 0;
  return ones >= 2 && ones <= 4 && (tens < 12 || tens > 14) ? 1 : 2;
}

const PART = /\{(\w+)\}|<(\w+)>(.*?)<\/\2>/g;

export function speaker(language: Language, words: Words): Speak {
  type Loose = Record<string, unknown>;

  function patternOf(text: Text, values: Loose): string {
    const pattern = words[text] ?? text.replace(/^\w+::/, "");
    return pattern.includes(" | ")
      ? pattern.split(" | ")[formOf(values.count as number, language)]!
      : pattern;
  }

  const shown = (name: string, values: Loose) =>
    name === "count" ? formats.number(values.count as number) : values[name];

  const say = ((text: Text, values: Loose = {}) =>
    patternOf(text, values).replace(/\{(\w+)\}/g, (_, name: string) => String(shown(name, values)))) as Say;
  const formats = formatsFor(language, say);

  function pieces(pattern: string, values: Loose): ReactNode {
    const found: ReactNode[] = [];
    let end = 0;
    for (const match of pattern.matchAll(PART)) {
      const [whole, name, tag, inner] = match;
      found.push(pattern.slice(end, match.index));
      if (name) found.push(shown(name, values) as ReactNode);
      else found.push((values[tag!] as (words: ReactNode) => ReactNode)(pieces(inner!, values)));
      end = match.index + whole.length;
    }
    found.push(pattern.slice(end));
    return createElement(Fragment, null, ...found);
  }

  return Object.assign(say, formats, {
    language,
    rich: (text: Text, values: Loose) => pieces(patternOf(text, values), values),
  }) as Speak;
}

export const english = speaker("en", {});

/*
 * For the few places that are not part of a component, such as the errors of a request. There is one language
 * for the whole tab. Not for the server: it writes pages for many people at the same time.
 */
let current = english;
export const spoken = () => current;
export const speakLike = (t: Speak) => void (current = t);
