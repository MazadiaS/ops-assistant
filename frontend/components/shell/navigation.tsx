"use client";

import {
  BookOpenIcon,
  Building2Icon,
  CircleCheckBigIcon,
  HistoryIcon,
  MicIcon,
  PlusIcon,
  ScrollTextIcon,
  SlidersHorizontalIcon,
  WorkflowIcon,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";

import { ConversationList } from "@/components/conversation-list";
import { useT } from "@/components/language";
import { Mark } from "@/components/shell/brand";
import { Notifications } from "@/components/shell/notifications";
import { UserMenu } from "@/components/shell/user-menu";
import { Button } from "@/components/ui/button";
import { useConversations } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { Plain } from "@/lib/speak";
import { cn } from "@/lib/utils";

type Place = { href: string; label: Plain; icon: LucideIcon };

export const WORK: Place[] = [
  { href: "/tasks", label: "Tasks", icon: CircleCheckBigIcon },
  { href: "/clients", label: "Clients", icon: Building2Icon },
  { href: "/knowledge", label: "Knowledge", icon: BookOpenIcon },
  { href: "/workflows", label: "Workflows", icon: WorkflowIcon },
  { href: "/activity", label: "Activity", icon: ScrollTextIcon },
];

export const isHere = (pathname: string, href: string) =>
  pathname === href || pathname.startsWith(`${href}/`);

/** How many conversations the navigation shows. */
const RECENT = 12;

export function Navigation({ onLeave }: { onLeave?: () => void }) {
  const t = useT();
  const { me, isAtLeast } = useSession();
  const pathname = usePathname();
  const recent = useConversations({ limit: RECENT });
  // On a phone the navigation covers the page. It closes when it has done its work.
  const begin = useRef(pathname);
  useEffect(() => {
    if (pathname !== begin.current) onLeave?.();
  }, [onLeave, pathname]);

  return (
    <div className="flex h-full min-h-0 flex-col gap-4 p-3">
      <div className="flex items-center gap-2.5 px-1 pt-1">
        <Mark />
        <div className="grid min-w-0 flex-1 leading-tight">
          <span className="font-bold tracking-tight">Ops Assistant</span>
          <span className="line-clamp-2 text-xs text-muted-foreground">{me.company_name}</span>
        </div>
        {/* On a phone they are in the bar at the top, where they are always in sight. */}
        {!onLeave && <Notifications />}
      </div>

      <div className="grid grid-cols-2 gap-2">
        <Button asChild>
          <Link href="/chat" aria-current={pathname === "/chat" ? "page" : undefined}>
            <PlusIcon /> {t("New chat")}
          </Link>
        </Button>
        <Button asChild variant="outline">
          <Link href="/voice" aria-current={isHere(pathname, "/voice") ? "page" : undefined}>
            <MicIcon /> {t("Talk")}
          </Link>
        </Button>
      </div>

      <nav aria-label={t("Pages")}>
        <ul className="grid gap-px">
          {WORK.map((place) => (
            <NavigationLink key={place.href} place={place} isCurrent={isHere(pathname, place.href)} />
          ))}
        </ul>
      </nav>

      <nav aria-label={t("Conversations")} className="flex min-h-0 flex-1 flex-col">
        <div className="flex items-center justify-between pr-1 pb-1 pl-2.5">
          <h2 className="text-xs font-semibold tracking-normal text-muted-foreground">
            {t("conversations::Recent")}
          </h2>
          <Link
            href="/history"
            aria-current={pathname === "/history" ? "page" : undefined}
            className="flex items-center gap-1 rounded-xs text-xs font-semibold text-muted-foreground hover:text-foreground aria-[current=page]:text-foreground pointer-coarse:py-2"
          >
            <HistoryIcon aria-hidden className="size-3" /> {t("conversations::All")}
          </Link>
        </div>
        <div className="-mx-1 min-h-0 flex-1 overflow-y-auto px-1 pb-1">
          {recent.data && recent.data.items.length > 0 ? (
            <ConversationList conversations={recent.data.items} />
          ) : (
            recent.data && (
              <p className="px-2.5 py-1 text-sm text-muted-foreground">
                {t("Your conversations will appear here.")}
              </p>
            )
          )}
        </div>
      </nav>

      <div className="grid gap-px border-t pt-3">
        {isAtLeast("admin") && (
          <ul>
            <NavigationLink
              place={{ href: "/admin", label: "Administration", icon: SlidersHorizontalIcon }}
              isCurrent={isHere(pathname, "/admin")}
            />
          </ul>
        )}
        <UserMenu />
      </div>
    </div>
  );
}

function NavigationLink({ place, isCurrent }: { place: Place; isCurrent: boolean }) {
  const t = useT();
  const Icon = place.icon;
  return (
    <li>
      <Link
        href={place.href}
        aria-current={isCurrent ? "page" : undefined}
        className={cn(
          "flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm font-semibold hover:bg-accent pointer-coarse:py-2.5",
          isCurrent && "bg-card ring-1 ring-border ring-inset hover:bg-card",
        )}
      >
        <Icon aria-hidden className={cn("size-4 text-muted-foreground", isCurrent && "text-primary")} />
        {t(place.label)}
      </Link>
    </li>
  );
}
