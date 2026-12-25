"use client";

import { useEffect, useRef, useState, type ComponentProps } from "react";

import { useT } from "@/components/language";
import { cn } from "@/lib/utils";

export function Table({ className, ...props }: ComponentProps<"table">) {
  const t = useT();
  const frame = useRef<HTMLDivElement>(null);
  const [isTooWide, setTooWide] = useState(false);
  useEffect(() => {
    const element = frame.current!;
    const observer = new ResizeObserver(() => setTooWide(element.scrollWidth > element.clientWidth));
    observer.observe(element);
    observer.observe(element.firstElementChild!);
    return () => observer.disconnect();
  }, []);
  return (
    <div
      ref={frame}
      // Whoever has no mouse and no finger scrolls with the arrow keys, and has to be able to get here.
      {...(isTooWide && { tabIndex: 0, role: "group", "aria-label": t("A wide table") })}
      className="relative w-full overflow-x-auto focus-visible:-outline-offset-2"
    >
      <table className={cn("w-full border-collapse text-sm", className)} {...props} />
    </div>
  );
}

export function Row({ className, ...props }: ComponentProps<"tr">) {
  return <tr className={cn("border-b last:border-b-0", className)} {...props} />;
}

export function Head({ className, ...props }: ComponentProps<"th">) {
  return (
    <th
      scope="col"
      className={cn(
        "h-9 px-3 text-left align-middle text-xs font-semibold whitespace-nowrap text-muted-foreground first:pl-4 last:pr-4",
        className,
      )}
      {...props}
    />
  );
}

export function Cell({ className, ...props }: ComponentProps<"td">) {
  return <td className={cn("min-w-0 px-3 py-2.5 align-middle first:pl-4 last:pr-4", className)} {...props} />;
}
