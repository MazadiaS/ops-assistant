import type { Change } from "@/components/admin/assistant/config";
import { useT } from "@/components/language";
import { diffLines, onlyChanges } from "@/lib/diff";
import { cn } from "@/lib/utils";

/** What is different, with the lines that went and the lines that came. */
export function Changes({ changes }: { changes: Change[] }) {
  const t = useT();
  if (!changes.length) return <p className="text-sm text-muted-foreground">{t("There is no difference.")}</p>;
  return (
    <ul className="grid gap-4">
      {changes.map(({ label, before, after }) => (
        <li key={label} className="grid gap-1.5">
          <h3 className="text-sm">{label}</h3>
          <div className="overflow-hidden rounded-md border text-[0.8rem] leading-relaxed">
            {onlyChanges(diffLines(before, after)).map((line, index) =>
              line === null ? (
                <p key={index} aria-hidden className="bg-secondary px-3 text-muted-foreground select-none">
                  ⋯
                </p>
              ) : (
                <p
                  key={index}
                  className={cn(
                    "flex gap-2 px-3 py-px",
                    line.type === "added" && "bg-done/12",
                    line.type === "removed" && "bg-destructive/10",
                    line.type === "same" && "text-muted-foreground",
                  )}
                >
                  <span aria-hidden className="w-2 shrink-0 select-none">
                    {line.type === "added" ? "+" : line.type === "removed" ? "−" : ""}
                  </span>
                  {line.type !== "same" && (
                    <span className="sr-only">
                      {line.type === "added" ? t("line::added") : t("line::removed")}:{" "}
                    </span>
                  )}
                  <span className="min-w-0 whitespace-pre-wrap wrap-anywhere">{line.text || "\u00a0"}</span>
                </p>
              ),
            )}
          </div>
        </li>
      ))}
    </ul>
  );
}
