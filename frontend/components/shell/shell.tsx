"use client";

import { BookOpenIcon, MenuIcon, MessageSquareTextIcon, MicIcon } from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useState, type ReactNode } from "react";

import { useT } from "@/components/language";
import { Problem } from "@/components/page";
import { Mark } from "@/components/shell/brand";
import { isHere, Navigation, WORK } from "@/components/shell/navigation";
import { Notifications } from "@/components/shell/notifications";
import { Button } from "@/components/ui/button";
import { VoiceBar } from "@/components/voice/voice-bar";
import { VoiceProvider } from "@/components/voice/voice-provider";
import { ANNOUNCEMENTS } from "@/lib/announce";
import { AssistantRunsProvider, useIsAssistantWorking } from "@/lib/assistant";
import { DraftsProvider } from "@/lib/drafts";
import { useLiveUpdates } from "@/lib/live";
import { usePlaces } from "@/lib/places";
import { SessionProvider } from "@/lib/session";
import { cn } from "@/lib/utils";

export function Shell({ children }: { children: ReactNode }) {
  return (
    <SessionProvider
      fallback={<Opening />}
      failed={(error, retry) => <Problem error={error} retry={retry} className="min-h-dvh content-center" />}
    >
      <DraftsProvider>
        <AssistantRunsProvider>
          <VoiceProvider>
            <Frame>{children}</Frame>
          </VoiceProvider>
        </AssistantRunsProvider>
      </DraftsProvider>
    </SessionProvider>
  );
}

function Opening() {
  const t = useT();
  return (
    <div role="status" className="grid min-h-dvh place-items-center">
      <Mark className="animate-in fill-mode-backwards delay-300 duration-500 fade-in-0" />
      <span className="sr-only">{t("Loading…")}</span>
    </div>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const t = useT();
  useLiveUpdates();
  usePlaces();
  return (
    <div className="flex h-dvh flex-col lg:flex-row">
      <a
        href="#content"
        // Without a new address, which the keys of the browser would have to go through as well.
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("content")?.focus();
        }}
        className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-primary-foreground focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        {t("Skip to the page")}
      </a>
      <aside aria-label={t("Sidebar")} className="hidden w-64 shrink-0 border-r lg:block">
        <Navigation />
      </aside>
      <PhoneBar />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <VoiceBar />
        <main id="content" tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto outline-none">
          {children}
        </main>
      </div>
      <PhoneTabs />
      <div id={ANNOUNCEMENTS} role="status" aria-live="polite" className="sr-only" />
    </div>
  );
}

function PhoneBar() {
  const t = useT();
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  return (
    <header className="flex h-12 shrink-0 items-center gap-1 border-b px-2 lg:hidden">
      <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
        <DialogPrimitive.Trigger asChild>
          <Button variant="ghost" size="icon" aria-label={t("Open the navigation")}>
            <MenuIcon className="size-5" />
          </Button>
        </DialogPrimitive.Trigger>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-[oklch(0.2_0.03_200/0.5)] data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0" />
          <DialogPrimitive.Content
            aria-describedby={undefined}
            className="fixed inset-y-0 left-0 z-40 w-[min(19rem,88vw)] bg-background shadow-raised outline-none data-open:animate-in data-open:slide-in-from-left data-closed:animate-out data-closed:slide-out-to-left"
          >
            <DialogPrimitive.Title className="sr-only">{t("Navigation")}</DialogPrimitive.Title>
            <Navigation onLeave={close} />
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
      <Link href="/chat" className="flex items-center gap-2 rounded-xs font-bold tracking-tight">
        <Mark className="size-6" /> Ops Assistant
      </Link>
      <div className="ml-auto">
        <Notifications />
      </div>
    </header>
  );
}

const TABS: typeof WORK = [
  { href: "/chat", label: "Chat", icon: MessageSquareTextIcon },
  { href: "/voice", label: "Talk", icon: MicIcon },
  ...WORK.slice(0, 2),
  // There is only room for one word.
  { href: "/knowledge", label: "tab::Knowledge", icon: BookOpenIcon },
];

/** Within reach of the thumb. */
function PhoneTabs() {
  const t = useT();
  const pathname = usePathname();
  const isWorking = useIsAssistantWorking();
  // The voice mode needs the space for its own keys, and in a chat the message field belongs at the bottom.
  if (isHere(pathname, "/voice") || pathname.startsWith("/chat/")) return null;
  return (
    <nav
      aria-label={t("Most used pages")}
      className="grid shrink-0 grid-cols-5 border-t pb-[env(safe-area-inset-bottom)] lg:hidden"
    >
      {TABS.map(({ href, label, icon: Icon }) => (
        <Link
          key={href}
          href={href}
          aria-current={isHere(pathname, href) ? "page" : undefined}
          className={cn(
            "grid h-13 content-center justify-items-center gap-0.5 text-[0.7rem] font-semibold text-muted-foreground focus-visible:-outline-offset-2",
            isHere(pathname, href) && "text-primary",
          )}
        >
          <Icon aria-hidden className={cn("size-5", href === "/chat" && isWorking && "lamp-busy")} />
          {t(label)}
        </Link>
      ))}
    </nav>
  );
}
