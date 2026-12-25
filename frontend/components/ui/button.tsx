import { cva, type VariantProps } from "class-variance-authority";
import { Slot } from "radix-ui";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

const buttonVariants = cva(
  [
    "inline-flex shrink-0 items-center justify-center gap-2 rounded-md text-sm font-semibold whitespace-nowrap select-none",
    // With aria-disabled the button keeps the focus while it cannot be used.
    "disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50",
    "[&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4",
  ],
  {
    variants: {
      variant: {
        default:
          "key bg-primary text-primary-foreground hover:bg-[color-mix(in_oklch,var(--primary),var(--foreground)_16%)]",
        outline:
          "key key-soft bg-card text-foreground ring-1 ring-border ring-inset hover:bg-accent aria-expanded:bg-accent",
        /** For a decision that the assistant waits for. */
        wait: "key bg-wait text-wait-foreground hover:bg-[color-mix(in_oklch,var(--wait),var(--wait-foreground)_10%)]",
        ghost: "text-foreground transition-colors hover:bg-accent aria-expanded:bg-accent",
        destructive: "key bg-destructive text-destructive-foreground hover:opacity-90",
        link: "h-auto rounded-xs px-0 text-primary underline-offset-4 hover:underline",
      },
      size: {
        // Fingers need more room than a mouse pointer.
        default: "h-9 px-3.5 pointer-coarse:h-11",
        sm: "h-8 px-2.5 pointer-coarse:h-10",
        lg: "h-11 px-5 text-base",
        icon: "size-9 pointer-coarse:size-11",
        "icon-sm": "size-8 pointer-coarse:size-10",
      },
    },
    compoundVariants: [{ variant: "link", className: "h-auto px-0 pointer-coarse:h-auto" }],
    defaultVariants: { variant: "default", size: "default" },
  },
);

type ButtonProps = ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean };

export function Button({ className, variant, size, asChild = false, type, ...props }: ButtonProps) {
  const Component = asChild ? Slot.Root : "button";
  return (
    <Component
      data-slot="button"
      // Without this, a button inside a form submits it.
      type={asChild ? undefined : (type ?? "button")}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  );
}
