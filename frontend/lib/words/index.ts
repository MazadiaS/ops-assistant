import type { Language } from "@/lib/languages";
import type { Words } from "@/lib/speak";

const LOAD: Record<Exclude<Language, "en">, () => Promise<Words>> = {
  ru: () => import("@/lib/words/ru").then(({ ru }) => ru),
  uz: () => import("@/lib/words/uz").then(({ uz }) => uz),
};
const loading = new Map<Language, Promise<Words>>();

/** Nobody has to load the languages that they do not read. English is in the code itself. */
export function wordsOf(language: Exclude<Language, "en">): Promise<Words> {
  let words = loading.get(language);
  if (!words) {
    words = LOAD[language]();
    // Without a connection, the next attempt has to be a new one.
    words.catch(() => loading.delete(language));
    loading.set(language, words);
  }
  return words;
}
