import Link from "next/link";
import type { ReactNode } from "react";

import { kindOfLink } from "@/lib/links";
import { cn } from "@/lib/utils";

/** A link inside the application. A small picture says what kind of thing it leads to. */
export function AppLink({
  href,
  children,
  className,
}: {
  href: string;
  children: ReactNode;
  className?: string;
}) {
  const kind = kindOfLink(href);
  return (
    <Link
      href={href}
      className={cn("rounded-xs font-semibold text-primary underline-offset-3 hover:underline", className)}
    >
      {kind === "page" ? (
        children
      ) : (
        <span data-kind={kind} className="link-picture">
          {children}
        </span>
      )}
    </Link>
  );
}
