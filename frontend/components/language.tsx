"use client";

import { useRouter } from "next/navigation";
import {
  createContext,
  use,
  useCallback,
  useContext,
  useLayoutEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { rememberLanguage, type Language } from "@/lib/languages";
import { english, speaker, speakLike, type Speak } from "@/lib/speak";
import { wordsOf } from "@/lib/words";

type InLanguage = {
  t: Speak;
  /** What somebody has chosen since this page was opened, if anything. */
  chosen?: Language;
  change: (language: Language) => void;
};

const LanguageContext = createContext<InLanguage>({ t: english, change: () => undefined });

/** Which language it is, the server says: it knows the choice of this browser, see middleware.ts. */
export function LanguageProvider({ language, children }: { language: Language; children: ReactNode }) {
  const router = useRouter();
  const [chosen, setChosen] = useState<Language>();
  const words = language === "en" ? null : use(wordsOf(language));
  const t = useMemo(() => (words ? speaker(language, words) : english), [language, words]);
  // Before the first request goes out: it says in which language the answer should be.
  useLayoutEffect(() => speakLike(t), [t]);

  /** Everything on the page stays as it is, also what somebody is writing. Only the words change. */
  const change = useCallback(
    (wanted: Language) => {
      setChosen(wanted);
      rememberLanguage(wanted);
      router.refresh();
    },
    [router],
  );
  const value = useMemo(() => ({ t, chosen, change }), [t, chosen, change]);
  return <LanguageContext value={value}>{children}</LanguageContext>;
}

/** Says something in the language of the page. How it works is written in lib/speak.ts. */
export const useT = () => useContext(LanguageContext).t;

export function useLanguage() {
  const { t, chosen, change } = useContext(LanguageContext);
  return { language: t.language, chosen, change };
}
