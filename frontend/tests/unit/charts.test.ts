import { describe, expect, it, test } from "vitest";

import { labelledDays, scaleFor } from "@/lib/scale";

describe("the lines of a chart", () => {
  const values = [0.0007, 0.02, 0.3, 1, 2, 3, 4, 7, 9.99, 10, 11, 37, 99, 100, 101, 640, 1_250, 98_765];

  test.each(values)("have room for %d", (largest) => {
    const { top, ticks } = scaleFor(largest);
    expect(top).toBeGreaterThanOrEqual(largest * 0.999);
    // Nor so much room that the bars look tiny.
    expect(top).toBeLessThan(largest * 2);
    expect(ticks.length).toBeGreaterThanOrEqual(3);
    expect(ticks.length).toBeLessThanOrEqual(5);
    expect(ticks[0]).toBe(0);
    expect(ticks.at(-1)).toBeCloseTo(top, 10);
  });

  test.each([1, 2, 3, 5, 8, 13])("are whole numbers for things that are counted, such as %d", (largest) => {
    const { ticks, top } = scaleFor(largest, true);
    expect(ticks.every(Number.isInteger)).toBe(true);
    expect(top).toBeGreaterThanOrEqual(largest);
  });

  it("exist without any value", () => {
    expect(scaleFor(0)).toEqual({ top: 1, ticks: [0] });
  });
});

describe("the days below a chart", () => {
  const days = (count: number) =>
    Array.from({ length: count }, (_, index) =>
      new Date(Date.UTC(2026, 8, 1) + index * 86_400_000).toISOString().slice(0, 10),
    );

  it("are all named when there are only a few", () => {
    expect(labelledDays(days(7))).toEqual([0, 1, 2, 3, 4, 5, 6]);
  });

  test.each([14, 30, 90, 365])("are Mondays when there are %d of them", (count) => {
    const all = days(count);
    const labelled = labelledDays(all);
    expect(labelled.length).toBeGreaterThan(1);
    expect(labelled.length).toBeLessThanOrEqual(7);
    expect(labelled.every((index) => new Date(`${all[index]}T00:00:00Z`).getUTCDay() === 1)).toBe(true);
  });
});
