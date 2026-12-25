export const isSame = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * What is different in the second one. Only that is sent: otherwise a form that has been open for a
 * while would set back what colleagues have changed meanwhile.
 */
export function changed<T extends object>(before: T, after: T): Partial<T> {
  const names = Object.keys(after) as (keyof T)[];
  const different = names.filter((name) => !isSame(before[name], after[name]));
  return Object.fromEntries(different.map((name) => [name, after[name]])) as Partial<T>;
}

/**
 * Whether a colleague has changed one of the same things meanwhile, and to something else.
 * Whoever saves now replaces that, and should know it.
 */
export function isOvertaken<T extends object>(before: T, saved: T, after: T) {
  const names = Object.keys(changed(before, after)) as (keyof T)[];
  return names.some((name) => !isSame(saved[name], before[name]) && !isSame(saved[name], after[name]));
}
