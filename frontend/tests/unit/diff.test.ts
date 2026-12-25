import { describe, expect, it, test } from "vitest";

import { diffLines, onlyChanges, type Line } from "@/lib/diff";

const marks = (lines: (Line | null)[]) =>
  lines.map((line) => (line ? `${{ same: " ", added: "+", removed: "-" }[line.type]}${line.text}` : "…"));

/** The same numbers every time, so that a failure can be repeated. */
function random(seed: number) {
  let state = seed;
  return (below: number) => {
    state = (state * 1_103_515_245 + 12_345) % 2 ** 31;
    return Math.floor((state / 2 ** 31) * below);
  };
}

describe("the difference between two versions", () => {
  it("names what has to go and what has to come", () => {
    expect(marks(diffLines("a\nb\nc\nd", "a\nc\nx\nd"))).toEqual([" a", "-b", " c", "+x", " d"]);
    expect(marks(diffLines("same", "same"))).toEqual([" same"]);
    expect(marks(diffLines("", "new"))).toEqual(["-", "+new"]);
  });

  test("leads from one to the other, whatever they are", () => {
    const next = random(7);
    for (let round = 0; round < 300; round++) {
      const text = () => Array.from({ length: next(9) + 1 }, () => "abcd"[next(4)]).join("\n");
      const [before, after] = [text(), text()];
      const lines = diffLines(before, after);
      const without = (type: Line["type"]) =>
        lines.flatMap((line) => (line.type === type ? [] : [line.text])).join("\n");
      expect(without("added")).toBe(before);
      expect(without("removed")).toBe(after);
    }
  });

  it("leaves out what is the same", () => {
    const before = Array.from({ length: 20 }, (_, index) => `line ${index}`);
    const after = before.with(10, "changed");
    expect(marks(onlyChanges(diffLines(before.join("\n"), after.join("\n"))))).toEqual([
      "…",
      " line 9",
      "-line 10",
      "+changed",
      " line 11",
      "…",
    ]);
  });

  it("is quick for long texts", () => {
    const text = (word: string) => Array.from({ length: 1_500 }, (_, index) => `${word} ${index}`).join("\n");
    const begin = performance.now();
    diffLines(text("before"), text("after"));
    expect(performance.now() - begin).toBeLessThan(1_000);
  });
});
