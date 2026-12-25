/** Where the lines of a chart go: round numbers, and enough room for the largest value. */
export function scaleFor(largest: number, isWhole = false): { top: number; ticks: number[] } {
  if (largest <= 0) return { top: 1, ticks: [0] };
  const rough = largest / 3;
  const power = 10 ** Math.floor(Math.log10(rough));
  let step = [1, 2, 2.5, 5, 10].map((factor) => factor * power).find((one) => one >= rough * 0.999)!;
  if (isWhole) step = Math.max(1, Math.ceil(step));
  const lines = Math.ceil((largest / step) * 0.999);
  return { top: lines * step, ticks: Array.from({ length: lines + 1 }, (_, index) => index * step) };
}

/** Which days get a label below the chart, so that the labels do not run into each other. */
export function labelledDays(days: readonly string[], most = 7): number[] {
  if (days.length <= most) return days.map((_, index) => index);
  const isMonday = (day: string) => new Date(`${day}T00:00:00Z`).getUTCDay() === 1;
  const mondays = days.flatMap((day, index) => (isMonday(day) ? [index] : []));
  const every = Math.ceil(mondays.length / most);
  return mondays.filter((_, index) => index % every === 0);
}
