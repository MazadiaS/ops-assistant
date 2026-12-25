import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { headers } from "next/headers";
import type { ReactNode } from "react";

import { LanguageProvider } from "@/components/language";
import { Providers } from "@/components/providers";
import { getT, pageLanguage } from "@/lib/server-language";

import "@fontsource-variable/atkinson-hyperlegible-mono/wght.css";
import "@fontsource-variable/atkinson-hyperlegible-next/wght-italic.css";
import "@fontsource-variable/atkinson-hyperlegible-next/wght.css";

import "./globals.css";

// Made by the Braille Institute so that similar characters stay apart: 0 and O, 1, l and I.
// People read serial numbers, licence keys and ticket numbers from these pages all day.
const text = localFont({
  src: "../node_modules/@fontsource-variable/atkinson-hyperlegible-next/files/atkinson-hyperlegible-next-latin-wght-normal.woff2",
  weight: "200 800",
  variable: "--font-text",
});
const figures = localFont({
  src: "../node_modules/@fontsource-variable/atkinson-hyperlegible-mono/files/atkinson-hyperlegible-mono-latin-wght-normal.woff2",
  weight: "200 800",
  variable: "--font-figures",
  adjustFontFallback: false,
});

export async function generateMetadata(): Promise<Metadata> {
  const t = await getT();
  return {
    title: { default: "Ops Assistant", template: "%s · Ops Assistant" },
    description: t("Ask, or just say it: the assistant looks things up and gets them done."),
    robots: { index: false },
  };
}

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#e9f3f2" },
    { media: "(prefers-color-scheme: dark)", color: "#0a1a1c" },
  ],
  // The keyboard of a phone makes the page smaller instead of covering the message field.
  interactiveWidget: "resizes-content",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // Reading the nonce also makes every page dynamic, which a nonce needs: it is different for each request.
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  const language = await pageLanguage();
  return (
    // The theme script sets a class before React starts, hence the expected difference.
    <html lang={language} suppressHydrationWarning className={`${text.variable} ${figures.variable}`}>
      <body>
        <LanguageProvider language={language}>
          <Providers nonce={nonce}>{children}</Providers>
        </LanguageProvider>
      </body>
    </html>
  );
}
