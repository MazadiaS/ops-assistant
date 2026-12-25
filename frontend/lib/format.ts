import type { Language } from "@/lib/languages";
import type { Say } from "@/lib/speak";

/*
 * Dates follow the time zone from the person's profile: it is also the one the assistant uses for "tomorrow".
 * Everything here that depends on the language is a part of `t`: t.shortDate(day, today), t.number(1234).
 */

const DAY = 24 * 60 * 60 * 1000;
/** Between a number and its unit, so that they stay on the same line. */
const NB = "\u00a0";

/** Not every browser knows Uzbek. Its numbers are written like the Russian ones, and its dates are made here. */
const LOCALE: Record<Language, string> = { en: "en-US", ru: "ru-RU", uz: "ru-RU" };
const WEEKDAYS_UZ = ["Yakshanba", "Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba"];
const MONTHS_UZ = "yanvar fevral mart aprel may iyun iyul avgust sentabr oktabr noyabr dekabr".split(" ");

const formatters = new Map<string, Intl.DateTimeFormat>();

function formatter(locale: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const key = locale + JSON.stringify(options);
  let found = formatters.get(key);
  if (!found) formatters.set(key, (found = new Intl.DateTimeFormat(locale, options)));
  return found;
}

/** The calendar day at a moment, as 2026-12-23. */
export function dayOf(moment: Date | string | number, timeZone: string): string {
  // Canadian English happens to write dates this way.
  return formatter("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(
    new Date(moment),
  );
}

/** Whole days from one calendar day to another; negative when it lies in the past. */
export function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / DAY);
}

export function initials(name: string): string {
  // "Ana Ruiz (Accounting)" is AR.
  const words = name.split(/\s+/).filter((word) => /^[\p{L}\p{N}]/u.test(word));
  return [words[0] ?? name.trim(), words.length > 1 ? words.at(-1) : undefined]
    .map((word) => (word ? [...word][0] : ""))
    .join("")
    .toUpperCase();
}

const capitalized = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export type Formats = ReturnType<typeof formatsFor>;

export function formatsFor(language: Language, t: Say) {
  const locale = LOCALE[language];

  const number = (value: number): string => value.toLocaleString(locale);

  /** "Dec 23", with the year only when it is not the current one. */
  function shortDate(day: string, today: string): string {
    const hasYear = day.slice(0, 4) !== today.slice(0, 4);
    if (language === "uz") {
      const [year, month, date] = day.split("-").map(Number) as [number, number, number];
      return `${date}-${MONTHS_UZ[month - 1]}${hasYear ? `, ${year}` : ""}`;
    }
    const options = {
      timeZone: "UTC",
      month: "short",
      day: "numeric",
      year: hasYear ? "numeric" : undefined,
    };
    return formatter(locale, options as Intl.DateTimeFormatOptions).format(new Date(`${day}T00:00:00Z`));
  }

  const clockTime = (moment: string, timeZone: string): string =>
    formatter(locale, { timeZone, hour: "numeric", minute: "2-digit" }).format(new Date(moment));

  /** Costs are counted in millionths of a dollar. Single questions cost less than a cent, so small amounts get more digits. */
  function money(micros: number, precision?: number): string {
    const dollars = micros / 1_000_000;
    const digits = precision ?? (dollars !== 0 && Math.abs(dollars) < 0.1 ? 4 : 2);
    return inDollars(dollars, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  const inDollars = (value: number, options: Intl.NumberFormatOptions): string =>
    value.toLocaleString(locale, { style: "currency", currency: "USD", ...options });

  return {
    number,
    shortDate,
    clockTime,
    money,

    dollars: (value: number): string =>
      inDollars(value, { minimumFractionDigits: Number.isInteger(value) ? 0 : 2 }),

    /** "today", "tomorrow", "in 3 days", "2 days late", or a date when it is further away. */
    dueLabel(due: string, today: string): string {
      const days = daysBetween(today, due);
      if (days === 0) return t("due::today");
      if (days === 1) return t("due::tomorrow");
      if (days < 0) return t("{count} day late | {count} days late", { count: -days });
      return days < 7 ? t("in {count} day | in {count} days", { count: days }) : shortDate(due, today);
    },

    /** "just now", "12 min ago", "3 h ago", "yesterday", "Dec 3". */
    timeAgo(moment: string, now: number, timeZone: string): string {
      const minutes = Math.floor((now - Date.parse(moment)) / 60_000);
      if (minutes < 1) return t("just now");
      if (minutes < 60) return t("{minutes} min ago", { minutes });
      const [then, today] = [dayOf(moment, timeZone), dayOf(now, timeZone)];
      const days = daysBetween(then, today);
      if (days === 0 || minutes < 6 * 60) return t("{hours} h ago", { hours: Math.floor(minutes / 60) });
      if (days === 1) return t("ago::yesterday");
      return days < 7 ? t("{count} day ago | {count} days ago", { count: days }) : shortDate(then, today);
    },

    fullTime(moment: string, timeZone: string): string {
      if (language === "uz")
        return `${shortDate(dayOf(moment, timeZone), "")}, ${clockTime(moment, timeZone)}`;
      return formatter(locale, { timeZone, dateStyle: "medium", timeStyle: "short" }).format(
        new Date(moment),
      );
    },

    /** "Today", "Yesterday", "Monday, December 21" */
    dayHeading(day: string, today: string): string {
      const days = daysBetween(day, today);
      if (days === 0) return t("heading::Today");
      if (days === 1) return t("heading::Yesterday");
      const date = new Date(`${day}T00:00:00Z`);
      if (language === "uz") return `${WEEKDAYS_UZ[date.getUTCDay()]}, ${shortDate(day, today)}`;
      const year = day.slice(0, 4) === today.slice(0, 4) ? undefined : "numeric";
      const options = { timeZone: "UTC", weekday: "long", month: "long", day: "numeric", year } as const;
      return capitalized(formatter(locale, options).format(date));
    },

    /** 1,234 is "1.2K". */
    compact(value: number): string {
      if (language !== "uz")
        return value.toLocaleString(locale, { notation: "compact", maximumFractionDigits: 1 });
      const [size, name] =
        value < 999.95
          ? [1, ""]
          : value < 999_950
            ? [1e3, "ming"]
            : value < 999_950_000
              ? [1e6, "mln"]
              : [1e9, "mlrd"];
      const short = (value / size).toLocaleString(locale, { maximumFractionDigits: 1 });
      return name ? `${short}${NB}${name}` : short;
    },

    percent(share: number): string {
      const text = share.toLocaleString(locale, {
        style: "percent",
        maximumFractionDigits: share < 0.1 ? 1 : 0,
      });
      return language === "uz" ? text.replace(/\s%$/, "%") : text;
    },

    fileSize(bytes: number): string {
      if (bytes < 1000) return t("{size} B", { size: bytes });
      // From here on it would be rounded to "1000 KB".
      if (bytes < 999_500) return t("{size} KB", { size: Math.round(bytes / 1000) });
      const megabytes = (bytes / 1_000_000).toLocaleString(locale, {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
        useGrouping: false,
      });
      return t("{size} MB", { size: megabytes });
    },

    /** How long something took: "85 ms", "1.4 s", "2 min 5 s". */
    took(milliseconds: number): string {
      const [ms, s, min] = [t("unit::ms"), t("unit::s"), t("unit::min")].map((unit) => NB + unit);
      if (milliseconds < 100) return `${Math.max(1, Math.round(milliseconds))}${ms}`;
      // First to the precision that is shown, or 59.7 seconds would become "60 s".
      const tenths = Math.round(milliseconds / 100);
      const oneDigit = { minimumFractionDigits: 1, maximumFractionDigits: 1 };
      if (tenths < 100) return (tenths / 10).toLocaleString(locale, oneDigit) + s;
      const seconds = Math.round(milliseconds / 1000);
      if (seconds < 60) return `${seconds}${s}`;
      const [minutes, rest] = [Math.floor(seconds / 60), seconds % 60];
      return rest ? `${minutes}${min} ${rest}${s}` : `${minutes}${min}`;
    },
  };
}
