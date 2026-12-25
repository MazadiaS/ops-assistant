"use client";

import { useEffect } from "react";

import { useLanguage } from "@/components/language";
import { rememberLanguage, type Language } from "@/lib/languages";

/** Whoever goes on from the start page finds the application in the same language. */
export function GoOnIn({ language }: { language: Language }) {
  const { language: current, change } = useLanguage();
  useEffect(() => {
    if (language === current) rememberLanguage(language);
    else change(language);
  }, [language, current, change]);
  return null;
}
