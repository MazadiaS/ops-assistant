import { describe, expect, it, test } from "vitest";

import { dayOf, daysBetween, initials } from "@/lib/format";
import { english, speaker } from "@/lib/speak";
import { ru } from "@/lib/words/ru";
import { uz } from "@/lib/words/uz";

const russian = speaker("ru", ru);
const uzbek = speaker("uz", uz);
const NEW_YORK = "America/New_York";
/** Between a number and its unit there is a space that does not break. */
const plain = (text: string) => text.replace(/[\u00a0\u202f]/g, " ");

describe("days", () => {
  it("belong to the time zone of the person", () => {
    expect(dayOf("2026-12-24T03:00:00Z", NEW_YORK)).toBe("2026-12-23");
    expect(dayOf("2026-12-24T03:00:00Z", "Asia/Tashkent")).toBe("2026-12-24");
  });

  it("are counted right when the clocks change", () => {
    expect(daysBetween("2026-03-07", "2026-03-09")).toBe(2);
    expect(daysBetween("2026-11-02", "2026-10-31")).toBe(-2);
  });

  test.each([
    ["2026-12-23", "today"],
    ["2026-12-24", "tomorrow"],
    ["2026-12-26", "in 3 days"],
    ["2026-12-30", "Dec 30"],
    ["2027-01-05", "Jan 5, 2027"],
    ["2026-12-22", "1 day late"],
    ["2023-01-01", "1,452 days late"],
  ])("%s is due %s", (due, expected) => {
    expect(english.dueLabel(due, "2026-12-23")).toBe(expected);
  });

  it("have a heading", () => {
    const heading = (day: string) => english.dayHeading(day, "2026-12-23");
    expect(heading("2026-12-23")).toBe("Today");
    expect(heading("2026-12-22")).toBe("Yesterday");
    expect(heading("2026-12-21")).toBe("Monday, December 21");
    expect(heading("2025-12-21")).toBe("Sunday, December 21, 2025");
  });
});

test.each([
  ["2026-12-23T11:59:40Z", "just now"],
  // The clock of this computer may be a little behind the one of the server.
  ["2026-12-23T12:00:30Z", "just now"],
  ["2026-12-23T11:48:00Z", "12 min ago"],
  ["2026-12-23T09:00:00Z", "3 h ago"],
  // The evening before, in New York, but only some hours ago.
  ["2026-12-23T04:30:00Z", "yesterday"],
  ["2026-12-22T15:00:00Z", "yesterday"],
  ["2026-12-20T15:00:00Z", "3 days ago"],
  ["2026-12-03T15:00:00Z", "Dec 3"],
  ["2025-12-03T15:00:00Z", "Dec 3, 2025"],
])("%s was %s", (moment, expected) => {
  expect(english.timeAgo(moment, Date.parse("2026-12-23T12:00:00Z"), NEW_YORK)).toBe(expected);
});

test.each([
  [0, "$0.00"],
  [1_234, "$0.0012"],
  [100_000, "$0.10"],
  [1_500_000, "$1.50"],
  [1_234_567_890, "$1,234.57"],
])("%d millionths of a dollar are %s", (micros, expected) => {
  expect(english.money(micros)).toBe(expected);
});

test.each([
  [0, "1 ms"],
  [85.4, "85 ms"],
  [1_400, "1.4 s"],
  [9_960, "10 s"],
  [59_700, "1 min"],
  [125_000, "2 min 5 s"],
])("%d milliseconds are %s", (milliseconds, expected) => {
  expect(plain(english.took(milliseconds))).toBe(expected);
});

test.each([
  [999, "999 B"],
  [1_000, "1 KB"],
  [999_499, "999 KB"],
  [999_999, "1.0 MB"],
  [24_600_000, "24.6 MB"],
])("%d bytes are %s", (bytes, expected) => {
  expect(english.fileSize(bytes)).toBe(expected);
});

test.each([
  ["Dana Whitfield", "DW"],
  ["Ana Ruiz (Accounting)", "AR"],
  ["  Jean  Luc  Picard ", "JP"],
  ["Cher", "C"],
  ["李小龙", "李"],
  ["Öykü Şahin", "ÖŞ"],
  ["", ""],
])("the initials of “%s” are %s", (name, expected) => {
  expect(initials(name)).toBe(expected);
});

test("numbers", () => {
  expect(english.compact(1_234)).toBe("1.2K");
  expect(english.percent(0.052)).toBe("5.2%");
  expect(english.percent(0.52)).toBe("52%");
  expect(english.percent(0)).toBe("0%");
  expect(english("{count} task | {count} tasks", { count: 1 })).toBe("1 task");
  expect(english("{count} task | {count} tasks", { count: 1_200 })).toBe("1,200 tasks");
});

describe("in Russian and Uzbek", () => {
  const TODAY = "2026-12-23";
  const NOON = Date.parse("2026-12-23T12:00:00Z");

  test.each([
    ["2026-12-23", "сегодня", "bugun"],
    ["2026-12-26", "через 3 дня", "3 kundan keyin"],
    ["2026-12-30", "30 дек.", "30-dekabr"],
    ["2027-05-05", "5 мая 2027 г.", "5-may, 2027"],
    ["2026-12-22", "просрочена на 1 день", "1 kun o‘tgan"],
  ])("something is due on %s", (due, inRussian, inUzbek) => {
    expect(plain(russian.dueLabel(due, TODAY))).toBe(inRussian);
    expect(uzbek.dueLabel(due, TODAY)).toBe(inUzbek);
  });

  test.each([
    ["2026-12-23T11:48:00Z", "12 мин назад", "12 daqiqa oldin"],
    ["2026-12-22T15:00:00Z", "вчера", "kecha"],
    ["2026-12-18T15:00:00Z", "5 дней назад", "5 kun oldin"],
  ])("%s was some time ago", (moment, inRussian, inUzbek) => {
    expect(russian.timeAgo(moment, NOON, NEW_YORK)).toBe(inRussian);
    expect(uzbek.timeAgo(moment, NOON, NEW_YORK)).toBe(inUzbek);
  });

  test("days and times", () => {
    expect(russian.dayHeading("2026-12-21", TODAY)).toBe("Понедельник, 21 декабря");
    expect(uzbek.dayHeading("2026-12-21", TODAY)).toBe("Dushanba, 21-dekabr");
    expect(uzbek.dayHeading("2025-12-21", TODAY)).toBe("Yakshanba, 21-dekabr, 2025");
    // Both have 24 hours, not "8:05 PM".
    expect(plain(russian.fullTime("2026-12-24T01:05:00Z", NEW_YORK))).toBe("23 дек. 2026 г., 20:05");
    expect(uzbek.fullTime("2026-12-24T01:05:00Z", NEW_YORK)).toBe("23-dekabr, 2026, 20:05");
  });

  test("numbers, money and sizes", () => {
    for (const t of [russian, uzbek]) {
      expect(plain(t.number(1_234_567))).toBe("1 234 567");
      expect(plain(t.money(1_500_000))).toBe("1,50 $");
    }
    expect([russian, uzbek].map((t) => plain(t.compact(1_234)))).toEqual(["1,2 тыс.", "1,2 ming"]);
    expect([russian, uzbek].map((t) => plain(t.compact(999_970)))).toEqual(["1 млн", "1 mln"]);
    expect([russian, uzbek].map((t) => plain(t.percent(0.052)))).toEqual(["5,2 %", "5,2%"]);
    expect([russian, uzbek].map((t) => plain(t.took(1_400)))).toEqual(["1,4 с", "1,4 s"]);
    expect([russian, uzbek].map((t) => plain(t.fileSize(24_600_000)))).toEqual(["24,6 МБ", "24,6 MB"]);
  });
});
