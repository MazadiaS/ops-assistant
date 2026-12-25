"use client";

import { CheckIcon, ChevronDownIcon } from "lucide-react";
import { Popover as PopoverPrimitive } from "radix-ui";
import { useId, useState, type KeyboardEvent } from "react";

import { useT } from "@/components/language";
import { CONTROL } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export type ComboboxOption = { value: string; label: string; detail?: string };

/** A select for long lists: the entries appear while one types. */
export function Combobox({
  id,
  value,
  label,
  onChange,
  options,
  onSearch,
  isLoading,
  none,
  placeholder,
  disabled,
  className,
  ...trigger
}: {
  id?: string;
  value: string | null;
  /** The name of the current value, which may not be among the options. */
  label: string | null;
  onChange: (option: ComboboxOption | null) => void;
  options: ComboboxOption[];
  /** What was typed. Who passes the options also filters them. */
  onSearch: (text: string) => void;
  isLoading?: boolean;
  /** What it says when nothing is chosen. */
  none: string;
  /** What can be typed, such as "Search a client". */
  placeholder: string;
  disabled?: boolean;
  className?: string;
  "aria-label"?: string;
  "aria-invalid"?: true;
  "aria-describedby"?: string;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [active, setActive] = useState(0);
  const list = useId();
  const entries: (ComboboxOption | null)[] = text ? options : [null, ...options];
  const current = Math.min(active, entries.length - 1);

  function change(isOpen: boolean) {
    setOpen(isOpen);
    if (isOpen) {
      setText("");
      onSearch("");
      setActive(0);
    }
  }

  function choose(option: ComboboxOption | null) {
    onChange(option);
    setOpen(false);
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "ArrowDown") setActive(Math.min(entries.length - 1, current + 1));
    else if (event.key === "ArrowUp") setActive(Math.max(0, current - 1));
    else if (event.key === "Enter") {
      // Never submits the form around it.
      if (entries.length) choose(entries[current] ?? null);
    } else return;
    event.preventDefault();
  }

  return (
    <PopoverPrimitive.Root open={open} onOpenChange={change}>
      <PopoverPrimitive.Trigger
        id={id}
        // As with a select, the name says what it is for, and the text inside is its value. Of a mere
        // button, a screen reader would only say the name.
        role="combobox"
        disabled={disabled}
        className={cn(
          CONTROL,
          "flex h-9 items-center justify-between gap-2 px-3 text-left pointer-coarse:h-11",
          !value && "text-muted-foreground",
          className,
        )}
        {...trigger}
      >
        <span className="truncate">{value ? label : none}</span>
        <ChevronDownIcon className="size-4 shrink-0 text-muted-foreground" />
      </PopoverPrimitive.Trigger>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content
          align="start"
          sideOffset={6}
          collisionPadding={12}
          className="z-50 w-(--radix-popover-trigger-width) min-w-64 rounded-lg border bg-popover text-sm shadow-raised outline-none data-open:animate-in data-open:fade-in-0"
        >
          <input
            role="combobox"
            aria-expanded
            aria-controls={list}
            aria-activedescendant={entries.length ? `${list}-${current}` : undefined}
            aria-label={placeholder}
            placeholder={placeholder}
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setActive(0);
              onSearch(event.target.value.trim());
            }}
            onKeyDown={onKeyDown}
            className="h-10 w-full border-b bg-transparent px-3 outline-none placeholder:text-muted-foreground pointer-coarse:text-[1rem]"
          />
          <ul id={list} role="listbox" className="max-h-64 overflow-y-auto p-1">
            {entries.map((option, index) => (
              <li
                key={option?.value ?? "none"}
                id={`${list}-${index}`}
                role="option"
                aria-selected={(option?.value ?? null) === value}
                ref={index === current ? (entry) => entry?.scrollIntoView({ block: "nearest" }) : undefined}
                onPointerMove={() => setActive(index)}
                onClick={() => choose(option)}
                className={cn(
                  "flex min-h-8 cursor-pointer items-center gap-2 rounded-md px-2.5 py-1.5 pointer-coarse:min-h-11",
                  index === current && "bg-accent",
                )}
              >
                <span className={cn("min-w-0 flex-1 truncate", !option && "text-muted-foreground")}>
                  {option?.label ?? none}
                </span>
                {option?.detail && <span className="truncate text-muted-foreground">{option.detail}</span>}
                {(option?.value ?? null) === value && <CheckIcon aria-hidden className="size-4 shrink-0" />}
              </li>
            ))}
            {text && !options.length && (
              <li className="px-2.5 py-2 text-muted-foreground">
                {isLoading ? t("Searching…") : t("Nothing found")}
              </li>
            )}
          </ul>
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
