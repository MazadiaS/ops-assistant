"use client";

import { ArrowLeftIcon } from "lucide-react";
import Link from "next/link";

import { goBackTo, useLastAddress } from "@/lib/places";

/** Leads to a list as somebody has left it. */
export function BackLink({ href, label }: { href: string; label: string }) {
  const address = useLastAddress(href);
  return (
    <Link
      href={address}
      // The place in the list is restored instead, see lib/places.ts.
      scroll={false}
      onNavigate={() => goBackTo(address)}
      className="flex w-fit items-center gap-1.5 rounded-xs text-sm font-semibold text-muted-foreground hover:text-foreground"
    >
      <ArrowLeftIcon aria-hidden className="size-4" />
      {label}
    </Link>
  );
}
