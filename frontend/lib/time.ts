"use client";

import { useMemo } from "react";

import { useT } from "@/components/language";
import { dayOf } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { useSession } from "@/lib/session";

/** Dates and times as this person sees them. */
export function useTime() {
  const t = useT();
  const { timezone } = useSession().me.user;
  const now = useNow();
  return useMemo(() => {
    const today = dayOf(now, timezone);
    return {
      today,
      dayOf: (moment: string) => dayOf(moment, timezone),
      ago: (moment: string) => t.timeAgo(moment, now, timezone),
      clock: (moment: string) => t.clockTime(moment, timezone),
      full: (moment: string) => t.fullTime(moment, timezone),
      /** Short, but exact: "Dec 23, 4:31 AM". */
      stamp: (moment: string) =>
        `${t.shortDate(dayOf(moment, timezone), today)}, ${t.clockTime(moment, timezone)}`,
      date: (day: string) => t.shortDate(day, today),
      due: (day: string) => t.dueLabel(day, today),
      isLate: (day: string) => day < today,
      heading: (day: string) => t.dayHeading(day, today),
    };
  }, [t, now, timezone]);
}
