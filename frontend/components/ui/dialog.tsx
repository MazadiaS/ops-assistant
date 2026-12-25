"use client";

import { XIcon } from "lucide-react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { useState, type ComponentProps, type ReactNode } from "react";

import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";
import { isFocusLost, wayBack } from "@/lib/focus";
import { cn } from "@/lib/utils";

export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogClose = DialogPrimitive.Close;

/** The second half of a double click lands beside the dialog that the first half has opened. */
const DOUBLE_CLICK_MS = 500;

type ContentProps = Omit<ComponentProps<typeof DialogPrimitive.Content>, "title"> & {
  title: ReactNode;
  description?: ReactNode;
  /** "center" for a question or a short form, "side" for the details of something. */
  placement?: "center" | "side";
  /** Sits next to the close button. */
  actions?: ReactNode;
};

export function DialogContent(props: ContentProps) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay
        // Pressing on it does not take the focus out of the dialog, for example after a double click.
        onMouseDown={(event) => event.preventDefault()}
        className="fixed inset-0 z-50 bg-[oklch(0.2_0.03_200/0.5)] data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0"
      />
      <Panel {...props} />
    </DialogPrimitive.Portal>
  );
}

/** On a phone both kinds come up from the bottom edge, within reach of the thumb. */
function Panel({
  title,
  description,
  placement = "center",
  actions,
  className,
  children,
  onCloseAutoFocus,
  onPointerDownOutside,
  ...props
}: ContentProps) {
  const t = useT();
  // This is only there while the dialog is open. When it is drawn for the first time, the focus is still
  // where it was. Radix has an event for that, but not if a field in the dialog takes the focus by itself.
  const [opened] = useState(() => ({ at: performance.now(), back: wayBack() }));
  return (
    <DialogPrimitive.Content
      className={cn(
        "fixed z-50 flex flex-col bg-popover text-foreground shadow-raised outline-none",
        "data-open:animate-in data-open:duration-300 data-open:ease-(--ease-out-soft) data-closed:animate-out data-closed:duration-150",
        "inset-x-0 bottom-0 max-h-[92dvh] rounded-t-xl data-open:slide-in-from-bottom-16 data-closed:slide-out-to-bottom-8 data-open:fade-in-0 data-closed:fade-out-0",
        placement === "center" &&
          "sm:inset-x-auto sm:top-1/2 sm:bottom-auto sm:left-1/2 sm:w-[calc(100%-3rem)] sm:max-w-lg sm:-translate-1/2 sm:rounded-xl sm:data-open:slide-in-from-bottom-4 sm:data-closed:slide-out-to-bottom-2",
        placement === "side" &&
          "sm:inset-y-0 sm:right-0 sm:left-auto sm:max-h-none sm:w-[min(36rem,calc(100%-4rem))] sm:rounded-none sm:border-l sm:data-open:slide-in-from-bottom-0 sm:data-open:slide-in-from-right-16 sm:data-closed:slide-out-to-bottom-0 sm:data-closed:slide-out-to-right-8",
        className,
      )}
      // Radix only knows the way back to a trigger. Many of our dialogs are opened by an address or a menu.
      onCloseAutoFocus={(event) => {
        onCloseAutoFocus?.(event);
        if (event.defaultPrevented) return;
        event.preventDefault();
        // Whatever was chosen in the dialog may already have led on to another place.
        if (isFocusLost()) opened.back();
      }}
      onPointerDownOutside={(event) => {
        onPointerDownOutside?.(event);
        // The time of the click itself: a slow computer may only get to it much later.
        const clicked = event.detail.originalEvent.timeStamp;
        if (clicked - opened.at < DOUBLE_CLICK_MS) event.preventDefault();
      }}
      // Radix asks for a description unless it is told that there is none.
      {...(!description && { "aria-describedby": undefined })}
      {...props}
    >
      <header className="flex items-start gap-3 px-5 pt-4 pb-3">
        <div className="min-w-0 flex-1 pt-1">
          <DialogPrimitive.Title className="text-lg leading-tight font-bold text-balance">
            {title}
          </DialogPrimitive.Title>
          {description && (
            <DialogPrimitive.Description className="mt-1 text-sm text-muted-foreground">
              {description}
            </DialogPrimitive.Description>
          )}
        </div>
        <div className="-mr-2 flex items-center gap-0.5">
          {actions}
          <DialogPrimitive.Close asChild>
            <Button variant="ghost" size="icon" aria-label={t("Close")}>
              <XIcon />
            </Button>
          </DialogPrimitive.Close>
        </div>
      </header>
      {children}
    </DialogPrimitive.Content>
  );
}

export function DialogBody({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("min-h-0 flex-1 overflow-y-auto px-5 pt-1 pb-5", className)} {...props} />;
}

export function DialogFooter({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-center justify-end gap-2 border-t px-5 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]",
        className,
      )}
      {...props}
    />
  );
}
