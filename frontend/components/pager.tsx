"use client";

import { useEffect } from "react";

import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";

export function Pager({
  total,
  offset,
  limit,
  onChange,
}: {
  total: number;
  offset: number;
  limit: number;
  onChange: (offset: number) => void;
}) {
  const t = useT();
  // The last entries were deleted, or do not fit the filters anymore. Then the part before them is the last one.
  const last = Math.max(0, Math.ceil(total / limit) - 1) * limit;
  const isPastTheEnd = offset > last;
  useEffect(() => {
    if (isPastTheEnd) onChange(last);
  }, [isPastTheEnd, last, onChange]);
  if (total <= limit && offset === 0) return null;
  return (
    <nav
      aria-label={t("Parts of the list")}
      className="flex items-center justify-between gap-3 border-t px-4 py-2.5 text-sm"
    >
      <p className="text-muted-foreground tabular-nums">
        {t("{from}–{to} of {total}", {
          from: t.number(Math.min(offset + 1, total)),
          to: t.number(Math.min(offset + limit, total)),
          total: t.number(total),
        })}
      </p>
      <div className="flex gap-2">
        <Button
          size="sm"
          variant="outline"
          aria-disabled={offset === 0}
          onClick={() => offset > 0 && onChange(Math.max(0, offset - limit))}
        >
          {t("list::Previous")}
        </Button>
        <Button
          size="sm"
          variant="outline"
          aria-disabled={offset + limit >= total}
          onClick={() => offset + limit < total && onChange(offset + limit)}
        >
          {t("list::Next")}
        </Button>
      </div>
    </nav>
  );
}
