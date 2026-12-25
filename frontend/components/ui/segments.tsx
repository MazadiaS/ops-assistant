"use client";

import { ToggleGroup } from "radix-ui";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

/** A row of keys of which exactly one is down. */
export function Segments<Value extends string>({
  label,
  value,
  onChange,
  options,
  className,
}: {
  label: string;
  value: Value;
  onChange: (value: Value) => void;
  options: readonly { value: Value; label: ReactNode; title?: string }[];
  className?: string;
}) {
  return (
    <ToggleGroup.Root
      type="single"
      aria-label={label}
      value={value}
      // Pressing the current one again must not switch everything off.
      onValueChange={(next) => next && onChange(next as Value)}
      className={cn(
        // Words are longer in some languages, and screens narrower. Then they stand below each other.
        "inline-flex w-fit max-w-full flex-wrap rounded-md bg-secondary p-0.5 ring-1 ring-border ring-inset",
        className,
      )}
    >
      {options.map((option) => (
        <ToggleGroup.Item
          key={option.value}
          value={option.value}
          title={option.title}
          className="flex h-8 flex-1 items-center justify-center gap-1.5 rounded-[4px] px-3 text-sm font-semibold whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground data-[state=on]:bg-card data-[state=on]:text-foreground data-[state=on]:shadow-[inset_0_-2px_0_var(--edge-soft),0_0_0_1px_var(--border)] pointer-coarse:h-10 [&_svg]:size-4"
        >
          {option.label}
        </ToggleGroup.Item>
      ))}
    </ToggleGroup.Root>
  );
}
