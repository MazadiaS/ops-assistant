export type Line = { type: "same" | "added" | "removed"; text: string };

/** What has to be taken out of a text and put into it, line by line, to get from one version to the other. */
export function diffLines(before: string, after: string): Line[] {
  const [a, b] = [before.split("\n"), after.split("\n")];
  // Most of a text stays as it is. Only the part in between has to be looked at closely.
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let end = 0;
  while (end < a.length - start && end < b.length - start && a.at(-1 - end) === b.at(-1 - end)) end++;
  const same = (text: string): Line => ({ type: "same", text });
  const middle = between(a.slice(start, a.length - end), b.slice(start, b.length - end));
  return [...a.slice(0, start).map(same), ...middle, ...a.slice(a.length - end).map(same)];
}

/** The longest common subsequence, by the book. */
function between(a: string[], b: string[]): Line[] {
  const width = b.length + 1;
  const length = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      length[i * width + j] =
        a[i] === b[j]
          ? length[(i + 1) * width + j + 1]! + 1
          : Math.max(length[(i + 1) * width + j]!, length[i * width + j + 1]!);
  const lines: Line[] = [];
  let [i, j] = [0, 0];
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      lines.push({ type: "same", text: a[i++]! });
      j++;
    } else if (i < a.length && (j === b.length || length[(i + 1) * width + j]! >= length[i * width + j + 1]!))
      lines.push({ type: "removed", text: a[i++]! });
    else lines.push({ type: "added", text: b[j++]! });
  }
  return lines;
}

/** Leaves out long stretches without a change. A null stands for lines that are not shown. */
export function onlyChanges(lines: Line[], around = 1): (Line | null)[] {
  const near = lines.map((_, index) =>
    lines.slice(Math.max(0, index - around), index + around + 1).some(({ type }) => type !== "same"),
  );
  return lines.flatMap((line, index) =>
    near[index] ? [line] : index === 0 || near[index - 1] ? [null] : [],
  );
}
