"use client";

import { BracesIcon } from "lucide-react";
import { useRef } from "react";

import type { Reference } from "@/components/admin/workflows/definition";
import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/menu";
import { cn } from "@/lib/utils";

/** A text with places in it that are filled in when the workflow runs. */
export function TemplateField({
  id,
  value,
  onChange,
  references,
  isLong,
  maxLength,
  placeholder,
  ...props
}: {
  id?: string;
  value: string;
  onChange: (value: string) => void;
  references: Reference[];
  isLong?: boolean;
  maxLength: number;
  placeholder?: string;
  "aria-label"?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: true;
}) {
  const t = useT();
  const field = useRef<HTMLInputElement & HTMLTextAreaElement>(null);
  /** Where the cursor should be after the menu has closed. */
  const cursor = useRef<number | null>(null);

  function insert(text: string) {
    const { selectionStart, selectionEnd } = field.current!;
    const [from, to] = [selectionStart ?? value.length, selectionEnd ?? value.length];
    cursor.current = from + text.length;
    onChange(value.slice(0, from) + text + value.slice(to));
  }

  const Control = isLong ? Textarea : Input;
  return (
    <div className="relative">
      <Control
        id={id}
        ref={field}
        value={value}
        maxLength={maxLength}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
        className={cn("pr-11", isLong && "min-h-20")}
        {...props}
      />
      <Menu>
        <MenuTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={t("Insert something from the workflow")}
            title={t("Insert something from the workflow")}
            className="absolute top-0.5 right-0.5 text-muted-foreground"
          >
            <BracesIcon />
          </Button>
        </MenuTrigger>
        <MenuContent
          className="max-h-72 overflow-y-auto"
          onCloseAutoFocus={(event) => {
            if (cursor.current === null) return;
            event.preventDefault();
            field.current?.focus();
            field.current?.setSelectionRange(cursor.current, cursor.current);
            cursor.current = null;
          }}
        >
          {references.map(({ label, text }) => (
            <MenuItem key={text} onSelect={() => insert(text)}>
              {label}
            </MenuItem>
          ))}
        </MenuContent>
      </Menu>
    </div>
  );
}
