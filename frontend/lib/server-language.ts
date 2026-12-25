import type { Metadata } from "next";
import { headers } from "next/headers";

import { isLanguage, LANGUAGE_HEADER, type Language } from "@/lib/languages";
import { english, speaker, type Plain, type Speak } from "@/lib/speak";
import { wordsOf } from "@/lib/words";

/** What the middleware has chosen for this request. */
export async function pageLanguage(): Promise<Language> {
  const language = (await headers()).get(LANGUAGE_HEADER);
  return isLanguage(language) ? language : "en";
}

/** For what the server writes itself, such as the title of a page. Components use `useT`. */
export async function getT(): Promise<Speak> {
  const language = await pageLanguage();
  return language === "en" ? english : speaker(language, await wordsOf(language));
}

/** export const generateMetadata = titled("Tasks"); */
export const titled =
  (title: Plain, more: Metadata = {}) =>
  async (): Promise<Metadata> => ({ title: (await getT())(title), ...more });
