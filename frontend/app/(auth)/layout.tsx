import Link from "next/link";
import type { ReactNode } from "react";

import { LanguageChoice } from "@/components/language-choice";
import { Mark } from "@/components/shell/brand";
import { SignalLine } from "@/components/signal-line";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="grid min-h-dvh content-center justify-items-center px-4 py-10">
      <div className="grid w-full max-w-sm gap-6">
        <Link href="/" className="flex items-center gap-3 justify-self-start rounded-md">
          <Mark className="size-10" />
          <span className="text-lg font-bold tracking-tight">Ops Assistant</span>
        </Link>
        <SignalLine state="waiting" className="h-12" />
        {children}
        <LanguageChoice className="mt-4" />
      </div>
    </main>
  );
}
