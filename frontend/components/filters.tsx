"use client";

import { SearchIcon, SlidersHorizontalIcon, XIcon } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";

import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { cn } from "@/lib/utils";

const SETTLE_MS = 220;

/** Searches while somebody types, but only when they pause for a moment. */
export function SearchField({
  label,
  placeholder = label,
  value,
  onChange,
  className,
}: {
  label: string;
  /** What can be searched for, if that is not obvious. */
  placeholder?: string;
  value: string;
  onChange: (value: string) => void;
  className?: string;
}) {
  const t = useT();
  const [text, setText] = useState(value);
  const told = useRef(value);
  // Changed from outside, for example with "Clear the filters".
  if (value !== told.current && value !== text.trim()) {
    told.current = value;
    setText(value);
  }
  const tell = useCallback(() => {
    const next = text.trim();
    if (next === told.current) return;
    told.current = next;
    onChange(next);
  }, [onChange, text]);
  useEffect(() => {
    const timer = setTimeout(tell, SETTLE_MS);
    return () => clearTimeout(timer);
  }, [tell]);

  return (
    <div className={cn("relative min-w-60 flex-1 max-sm:basis-full sm:max-w-80", className)}>
      <SearchIcon
        aria-hidden
        className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
      />
      <Input
        type="search"
        aria-label={label}
        placeholder={placeholder}
        value={text}
        maxLength={200}
        onChange={(event) => setText(event.target.value)}
        // Not after a click on a result: a new address would cancel the way there.
        onBlur={tell}
        className="pr-9 pl-9 [&::-webkit-search-cancel-button]:hidden"
      />
      {text && (
        <button
          type="button"
          aria-label={t("Clear the search")}
          onClick={() => setText("")}
          className="absolute top-1/2 right-1.5 grid size-7 -translate-y-1/2 place-items-center rounded-sm text-muted-foreground hover:text-foreground"
        >
          <XIcon className="size-4" />
        </button>
      )}
    </div>
  );
}

/** Radix does not allow an empty value. */
const ANY = "any";

/** One thing to filter by. The first entry means: everything. */
export function Filter({
  label,
  value,
  onChange,
  any,
  options,
  className,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** What it says when nothing is filtered. */
  any: string;
  options: readonly { value: string; label: string }[];
  className?: string;
}) {
  return (
    <Select
      aria-label={label}
      value={value || ANY}
      onChange={(next) => onChange(next === ANY ? "" : next)}
      options={[{ value: ANY, label: any }, ...options]}
      className={cn(FILTER, value && ACTIVE, className)}
    />
  );
}

const FILTER = "w-auto max-w-56 min-w-32";
const ACTIVE = "border-primary font-semibold text-foreground";

/** For controls that are not a <Filter>, but stand beside one. */
export const filterStyle = (isActive: boolean) => cn(FILTER, "text-foreground", isActive && ACTIVE);

/** Search and filters in one row, above a list. */
export function FilterRow({
  children,
  more,
  active = 0,
}: {
  children: ReactNode;
  /** On a phone these stay behind a key, or the list would begin far down. */
  more?: ReactNode;
  /** How many of those are in use. */
  active?: number;
}) {
  const t = useT();
  const [isOpen, setOpen] = useState(false);
  const id = useId();
  return (
    <div className="flex flex-wrap items-center gap-2">
      {children}
      {more && (
        <>
          <Button
            variant="outline"
            aria-expanded={isOpen}
            aria-controls={id}
            onClick={() => setOpen(!isOpen)}
            className={cn("sm:hidden", active > 0 && "ring-primary")}
          >
            <SlidersHorizontalIcon /> {active > 0 ? t("Filters ({active})", { active }) : t("Filters")}
          </Button>
          <div id={id} className={cn("contents", !isOpen && "max-sm:hidden")}>
            {more}
          </div>
        </>
      )}
    </div>
  );
}
