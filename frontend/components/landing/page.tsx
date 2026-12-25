import type { Metadata } from "next";
import { cookies, headers } from "next/headers";

import { Landing } from "@/components/landing/landing";
import { TEXTS } from "@/lib/landing/texts";
import { LANGUAGES, type Language } from "@/lib/languages";
import { SESSION_HINT } from "@/lib/session-hint";

export async function LandingPage({ language }: { language: Language }) {
  return <Landing language={language} isSignedIn={(await cookies()).has(SESSION_HINT)} />;
}

/** The only pages that search engines may show, and that have a picture when somebody passes the link on. */
export async function landingMetadata(language: Language): Promise<Metadata> {
  const { title, description } = TEXTS[language].meta;
  const received = await headers();
  const scheme = received.get("x-forwarded-proto") ?? "http";
  return {
    metadataBase: new URL(`${scheme}://${received.get("host") ?? "localhost"}`),
    title: { absolute: title },
    description,
    robots: { index: true, follow: true },
    alternates: {
      canonical: `/${language}`,
      languages: { ...Object.fromEntries(LANGUAGES.map((one) => [one, `/${one}`])), "x-default": "/" },
    },
    openGraph: {
      type: "website",
      siteName: "Ops Assistant",
      title,
      description,
      url: `/${language}`,
      locale: language,
      images: [{ url: `/landing/preview-${language}.png`, width: 1200, height: 630, alt: title }],
    },
    twitter: { card: "summary_large_image" },
  };
}
