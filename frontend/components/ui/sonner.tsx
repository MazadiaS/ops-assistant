"use client";

import { CircleCheckIcon, InfoIcon, TriangleAlertIcon } from "lucide-react";
import { useTheme } from "next-themes";
import type { CSSProperties } from "react";
import { Toaster as Sonner, type ToasterProps } from "sonner";

import { useT } from "@/components/language";

export function Toaster() {
  const t = useT();
  const { resolvedTheme } = useTheme();
  return (
    <Sonner
      theme={(resolvedTheme ?? "light") as ToasterProps["theme"]}
      // The lower half belongs to the field one is writing in, and on a phone to the navigation and the keyboard.
      // How long a message stays: lib/notify.ts.
      position="top-center"
      closeButton
      containerAriaLabel={t("Notifications")}
      icons={{
        success: <CircleCheckIcon className="size-4 text-done" />,
        info: <InfoIcon className="size-4 text-primary" />,
        warning: <TriangleAlertIcon className="size-4 text-wait-ink" />,
        error: <TriangleAlertIcon className="size-4 text-destructive" />,
      }}
      style={
        {
          "--normal-bg": "var(--popover)",
          "--normal-text": "var(--foreground)",
          "--normal-border": "var(--border)",
          "--border-radius": "8px",
          fontFamily: "inherit",
        } as CSSProperties
      }
      toastOptions={{
        closeButtonAriaLabel: t("Close"),
        style: { fontSize: "var(--text-sm)" },
        classNames: {
          // Their own sizes of 20 and 24 px are too small for a finger.
          closeButton: "size-7!",
          actionButton: "h-8! rounded-md! bg-primary! px-3! text-primary-foreground! pointer-coarse:h-11!",
        },
      }}
    />
  );
}
