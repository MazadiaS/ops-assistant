import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

export const CONTROL = cn(
  "w-full min-w-0 rounded-md border border-input bg-card text-sm transition-colors placeholder:text-muted-foreground",
  "focus-visible:outline-2 focus-visible:outline-offset-0 focus-visible:outline-ring",
  "aria-invalid:border-destructive aria-invalid:outline-destructive disabled:cursor-not-allowed disabled:opacity-60",
  // iOS zooms into fields whose text is smaller than 16 pixels.
  "pointer-coarse:text-[1rem]",
);

export function Input({ className, ...props }: ComponentProps<"input">) {
  return <input className={cn(CONTROL, "h-9 px-3 pointer-coarse:h-11", className)} {...props} />;
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return (
    <textarea
      className={cn(CONTROL, "field-sizing-content min-h-20 px-3 py-2 leading-relaxed", className)}
      {...props}
    />
  );
}
