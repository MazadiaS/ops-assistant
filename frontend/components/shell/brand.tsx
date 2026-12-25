import { cn } from "@/lib/utils";

/** Two ends of a wire and a key that connects them: a person, the assistant, and a decision in between. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={cn("size-8", className)}>
      <rect width="32" height="32" rx="7" fill="var(--primary)" />
      <g stroke="var(--primary-foreground)" strokeWidth="2.25" strokeLinecap="round" fill="none">
        <path d="M6.5 19h5M20.5 19h5" />
        <path d="m11.5 19 8-6.5" />
      </g>
      <circle cx="11.5" cy="19" r="2.1" fill="var(--primary-foreground)" />
      <circle cx="20.5" cy="19" r="2.1" fill="var(--wait)" />
    </svg>
  );
}
