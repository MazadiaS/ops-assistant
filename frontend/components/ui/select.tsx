"use client";

import { CheckIcon, ChevronDownIcon } from "lucide-react";
import { Select as SelectPrimitive } from "radix-ui";
import type { ComponentProps, ReactNode } from "react";

import { CONTROL } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export type SelectOption = { value: string; label: string; icon?: ReactNode; detail?: string };

type Props = {
  value: string;
  onChange: (value: string) => void;
  options: readonly SelectOption[];
  placeholder?: string;
  disabled?: boolean;
  className?: string;
} & Pick<ComponentProps<"button">, "id" | "aria-label" | "aria-invalid" | "aria-describedby">;

export function Select({ value, onChange, options, placeholder, disabled, className, ...trigger }: Props) {
  return (
    <SelectPrimitive.Root value={value} onValueChange={onChange} disabled={disabled}>
      <SelectPrimitive.Trigger
        className={cn(
          CONTROL,
          "flex h-9 items-center justify-between gap-2 px-3 text-left whitespace-nowrap data-placeholder:text-muted-foreground pointer-coarse:h-11 [&>span]:truncate",
          className,
        )}
        {...trigger}
      >
        <span className="flex min-w-0 items-center gap-2 [&>span]:truncate">
          {options.find((option) => option.value === value)?.icon}
          <SelectPrimitive.Value placeholder={placeholder} />
        </span>
        <SelectPrimitive.Icon asChild>
          <ChevronDownIcon className="size-4 shrink-0 text-muted-foreground" />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content
          position="popper"
          sideOffset={6}
          collisionPadding={12}
          className="z-50 max-h-(--radix-select-content-available-height) max-w-[calc(100vw-1.5rem)] min-w-(--radix-select-trigger-width) origin-(--radix-select-content-transform-origin) overflow-hidden rounded-lg border bg-popover text-sm shadow-raised data-open:animate-in data-open:fade-in-0 data-open:zoom-in-95"
        >
          <SelectPrimitive.Viewport className="p-1">
            {options.map((option) => (
              <SelectPrimitive.Item
                key={option.value}
                value={option.value}
                className="relative flex min-h-8 items-center gap-2 rounded-md py-1.5 pr-9 pl-2.5 outline-none select-none data-disabled:opacity-50 data-highlighted:bg-accent pointer-coarse:min-h-11"
              >
                {option.icon}
                <SelectPrimitive.ItemText>{option.label}</SelectPrimitive.ItemText>
                {option.detail && <span className="text-muted-foreground">{option.detail}</span>}
                <SelectPrimitive.ItemIndicator className="absolute right-2.5">
                  <CheckIcon className="size-4" />
                </SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
}
