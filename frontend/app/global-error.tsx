"use client";

import { spoken } from "@/lib/speak";

import "./globals.css";

/** The last resort: not even the frame of the application could be shown. */
export default function GlobalError({ reset }: { error: Error; reset: () => void }) {
  const t = spoken();
  return (
    <html lang={t.language}>
      <body>
        <main className="grid min-h-dvh content-center justify-items-center gap-4 px-6 text-center">
          <h1 className="text-xl">{t("Ops Assistant stopped working")}</h1>
          <p className="max-w-sm">
            {t("Something unexpected happened. Loading the page again usually helps.")}
          </p>
          <button
            type="button"
            onClick={reset}
            className="key h-10 rounded-md bg-primary px-5 font-semibold text-primary-foreground"
          >
            {t("Load again")}
          </button>
        </main>
      </body>
    </html>
  );
}
