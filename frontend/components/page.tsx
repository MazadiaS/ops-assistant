import { CircleAlertIcon } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

import { BackLink } from "@/components/back-link";
import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";
import { ApiError, messageOf } from "@/lib/api-client";
import { cn } from "@/lib/utils";

/** The frame of a page. "wide" is for tables. */
export function Page({ wide, className, ...props }: ComponentProps<"div"> & { wide?: boolean }) {
  return (
    <div
      className={cn(
        "mx-auto grid w-full content-start gap-5 px-4 pt-5 pb-16 sm:px-6 lg:pt-7",
        wide ? "max-w-7xl" : "max-w-4xl",
        className,
      )}
      {...props}
    />
  );
}

export function PageHeader({
  title,
  description,
  back,
  actions,
}: {
  title: ReactNode;
  description?: ReactNode;
  back?: { href: string; label: string };
  actions?: ReactNode;
}) {
  return (
    <header className="grid gap-2">
      {back && <BackLink {...back} />}
      <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
        <div className="grid min-w-0 gap-1">
          <h1 className="text-xl wrap-anywhere lg:text-2xl">{title}</h1>
          {description && <div className="max-w-2xl text-sm text-muted-foreground">{description}</div>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </header>
  );
}

/** A sheet that lies on the enamel. */
export function Sheet({ className, ...props }: ComponentProps<"section">) {
  return <section className={cn("min-w-0 rounded-lg border bg-card", className)} {...props} />;
}

export function SheetHeader({
  title,
  description,
  actions,
  className,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <header className={cn("flex flex-wrap items-start justify-between gap-3 px-4 pt-3.5 pb-3", className)}>
      <div className="grid min-w-0 gap-0.5">
        <h2 className="text-base">{title}</h2>
        {description && <p className="max-w-prose text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Empty({
  title,
  action,
  className,
  children,
}: {
  title: string;
  action?: ReactNode;
  className?: string;
  children?: ReactNode;
}) {
  return (
    <div className={cn("grid justify-items-center gap-2 px-6 py-12 text-center", className)}>
      <p className="font-bold">{title}</p>
      {children && <div className="max-w-sm text-sm text-muted-foreground">{children}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/** Something could not be loaded. */
export function Problem({
  error,
  retry,
  className,
}: {
  error: unknown;
  retry?: () => void;
  className?: string;
}) {
  const t = useT();
  const isMissing = error instanceof ApiError && error.status === 404;
  return (
    <Empty
      title={isMissing ? t("This does not exist, or not anymore") : t("This could not be loaded")}
      action={
        !isMissing &&
        retry && (
          <Button variant="outline" onClick={retry}>
            {t("Try again")}
          </Button>
        )
      }
      className={className}
    >
      <p role="alert">{messageOf(error)}</p>
    </Empty>
  );
}

/** Above the buttons of a form: what the server has to say about it. */
export function FormError({ error, className }: { error: unknown; className?: string }) {
  if (!error) return null;
  return (
    <p
      role="alert"
      className={cn(
        "flex items-start gap-2 rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive",
        className,
      )}
    >
      <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0" />
      {messageOf(error)}
    </p>
  );
}

/** Older entries come below those that are already there. */
export function ShowMore({
  pages,
  children,
}: {
  pages: {
    hasNextPage: boolean;
    isFetchingNextPage: boolean;
    isFetchNextPageError: boolean;
    error: unknown;
    fetchNextPage: () => unknown;
  };
  children: ReactNode;
}) {
  const t = useT();
  if (!pages.hasNextPage) return null;
  return (
    <div className="grid justify-items-start gap-2">
      <Button
        variant="outline"
        aria-disabled={pages.isFetchingNextPage}
        onClick={() => void pages.fetchNextPage()}
      >
        {pages.isFetchingNextPage ? t("Loading…") : children}
      </Button>
      {pages.isFetchNextPageError && <FormError error={pages.error} />}
    </div>
  );
}

/** The outlines of a list that is still loading. They appear only if it takes a moment. */
export function Loading({ rows = 5, className }: { rows?: number; className?: string }) {
  const t = useT();
  return (
    <div role="status" className={cn("grid gap-3 p-4", className)}>
      <span className="sr-only">{t("Loading…")}</span>
      {Array.from({ length: rows }, (_, index) => (
        <div
          key={index}
          style={{ width: `${92 - ((index * 17) % 40)}%` }}
          className="h-4 animate-in rounded-sm bg-secondary fill-mode-backwards delay-200 duration-500 fade-in-0"
        />
      ))}
    </div>
  );
}

/** For a form that opens with what somebody has written before. */
export function FromBefore() {
  const t = useT();
  return (
    <p className="text-sm text-muted-foreground">
      {t("You have not saved this the last time. “Cancel” throws your changes away.")}
    </p>
  );
}

/** For a form, when a colleague has saved the same thing since somebody began with it. */
export function Overtaken() {
  const t = useT();
  return (
    <span role="alert" className="block text-sm text-destructive">
      {t("Somebody has saved something else since you began. If you save now, you replace it.")}
    </span>
  );
}

/** Facts about something, as a list of names and values. */
export function Facts({ items, className }: { items: [string, ReactNode][]; className?: string }) {
  return (
    <dl className={cn("grid gap-x-6 gap-y-3 text-sm", className)}>
      {items
        .filter(([, value]) => value !== null && value !== undefined && value !== "" && value !== false)
        .map(([name, value]) => (
          <div key={name} className="grid min-w-0 content-start gap-0.5">
            <dt className="text-xs text-muted-foreground">{name}</dt>
            <dd className="min-w-0 wrap-anywhere">{value}</dd>
          </div>
        ))}
    </dl>
  );
}
