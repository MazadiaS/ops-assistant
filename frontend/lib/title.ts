"use client";

import { useEffect } from "react";

import { useLanguage } from "@/components/language";

const APP = "Ops Assistant";

/**
 * The name of what is open, for the tab and the history of the browser. The server cannot put it there:
 * it does not know who asks, and the name may not be meant for everybody.
 */
export function useTitle(name: string | undefined) {
  const { language } = useLanguage();
  useEffect(() => {
    if (!name) return;
    const [before, mine] = [document.title, `${name} · ${APP}`];
    document.title = mine;
    return () => {
      // The next page may have written its own already.
      if (document.title === mine) document.title = before;
    };
    // With another language, the title of the page comes from the server once more.
  }, [name, language]);
}
