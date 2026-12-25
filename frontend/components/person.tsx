import { useT } from "@/components/language";
import { initials } from "@/lib/format";
import { cn } from "@/lib/utils";

export function Avatar({ name, className }: { name: string; className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-6 shrink-0 place-items-center rounded-full bg-accent text-[0.625rem] font-bold text-foreground",
        className,
      )}
    >
      {initials(name)}
    </span>
  );
}

export function PersonName({
  person,
  fallback,
}: {
  person: { full_name: string } | null;
  fallback?: string;
}) {
  const t = useT();
  if (!person) return <span className="text-muted-foreground">{fallback ?? t("Nobody")}</span>;
  return (
    <span className="inline-flex min-w-0 items-center gap-2 align-middle">
      <Avatar name={person.full_name} />
      <span className="truncate">{person.full_name}</span>
    </span>
  );
}
