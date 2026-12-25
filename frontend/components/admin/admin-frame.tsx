"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";

import { useT } from "@/components/language";
import { Empty, Page, PageHeader } from "@/components/page";
import { isHere } from "@/components/shell/navigation";
import { useSession } from "@/lib/session";
import type { Plain } from "@/lib/speak";
import { cn } from "@/lib/utils";

const PLACES: { href: string; label: Plain }[] = [
  { href: "/admin", label: "Overview" },
  { href: "/admin/conversations", label: "Conversations" },
  { href: "/admin/assistant", label: "Assistant" },
  { href: "/admin/tools", label: "Permissions" },
  { href: "/admin/workflows", label: "Workflows" },
  { href: "/admin/people", label: "People" },
  { href: "/admin/audit", label: "Audit log" },
  { href: "/admin/settings", label: "Settings" },
];

/** Hiding these pages is only a courtesy: the server gives their data to administrators only. */
export function AdminFrame({ children }: { children: ReactNode }) {
  const t = useT();
  const { isAtLeast } = useSession();
  const pathname = usePathname();
  const current = useRef<HTMLAnchorElement>(null);
  // On a phone the current entry can lie outside of what one sees.
  useEffect(() => {
    current.current?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [pathname]);

  if (!isAtLeast("admin"))
    return (
      <Page>
        <PageHeader title={t("Administration")} />
        <Empty title={t("Only administrators can open this page")}>
          {t("Ask one of them if something needs to be changed.")}
        </Empty>
      </Page>
    );
  return (
    <>
      <nav
        aria-label={t("Administration")}
        className="sticky top-0 z-20 overflow-x-auto border-b bg-background [scrollbar-width:none]"
      >
        <ul className="mx-auto flex w-full max-w-7xl gap-1 px-2 sm:px-4">
          {PLACES.map(({ href, label }) => {
            const isCurrent = href === "/admin" ? pathname === href : isHere(pathname, href);
            return (
              <li key={href}>
                <Link
                  ref={isCurrent ? current : undefined}
                  href={href}
                  aria-current={isCurrent ? "page" : undefined}
                  className={cn(
                    "flex h-11 items-center border-b-2 border-transparent px-2.5 text-sm font-semibold whitespace-nowrap text-muted-foreground hover:text-foreground focus-visible:-outline-offset-2",
                    isCurrent && "border-primary text-foreground",
                  )}
                >
                  {t(label)}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      {children}
    </>
  );
}
