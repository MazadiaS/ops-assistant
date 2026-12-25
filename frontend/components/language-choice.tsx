"use client";

import { useLanguage, useT } from "@/components/language";
import { Segments } from "@/components/ui/segments";
import { LANGUAGE_NAMES, LANGUAGES } from "@/lib/languages";

/** Every language under its own name: whoever looks for theirs may not know the others. */
export const LANGUAGE_OPTIONS = LANGUAGES.map((value) => ({
  value,
  label: <span lang={value}>{LANGUAGE_NAMES[value]}</span>,
}));

/** For the pages before the sign-in. After it, the choice belongs to the person: see the menu of the user. */
export function LanguageChoice({ className }: { className?: string }) {
  const t = useT();
  const { language, change } = useLanguage();
  return (
    <Segments
      label={t("Language")}
      value={language}
      onChange={change}
      options={LANGUAGE_OPTIONS}
      className={className}
    />
  );
}
