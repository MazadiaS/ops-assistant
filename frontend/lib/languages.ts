/** The application speaks these. On the start page, each has an address of its own: /en, /ru, /uz. */
export const LANGUAGES = ["en", "ru", "uz"] as const;
export type Language = (typeof LANGUAGES)[number];

export const LANGUAGE_NAMES: Record<Language, string> = { en: "English", ru: "Русский", uz: "O‘zbekcha" };

/** The middleware tells the pages with this header which language it has chosen. */
export const LANGUAGE_HEADER = "x-language";

/** What was last chosen in this browser. The profile of a person goes before it. */
export const LANGUAGE_COOKIE = "ops_language";

export const isLanguage = (value: string | null | undefined): value is Language =>
  LANGUAGES.includes(value as Language);

/** The first language in the settings of the browser that we speak, else English. */
export function preferredLanguage(accepted: string | null): Language {
  const wanted = (accepted ?? "")
    .split(",")
    .map((entry) => {
      const [tag = "", ...parameters] = entry.split(";").map((part) => part.trim().toLowerCase());
      const weight = parameters.find((parameter) => parameter.startsWith("q="))?.slice(2);
      return { language: tag.split("-")[0], weight: weight === undefined ? 1 : Number(weight) || 0 };
    })
    .filter(({ weight }) => weight > 0)
    .sort((one, other) => other.weight - one.weight);
  return wanted.map(({ language }) => language).find(isLanguage) ?? "en";
}

/** For the next page that comes from the server. */
export function rememberLanguage(language: Language) {
  const secure = window.location.protocol === "https:" ? "; secure" : "";
  document.cookie = `${LANGUAGE_COOKIE}=${language}; path=/; max-age=31536000; samesite=lax${secure}`;
}
