/** Words that stand in nearly every question, and say nothing about its subject. */
const COMMON = new Set(
  (
    "a an and any are as at be been but by can could did do does for from get gets had has have how i if in " +
    "into is it its may me might must my no not of on or our out should so than that the their them then there these they " +
    "this to too up us was we were what when where which who whom whose why will with would you your " +
    "а без был была были было быть в вам вас ваш ваша во все всё вы где для до его ее её если есть ещё же за и из или им их " +
    "к как какая какие какой когда кому кто ли мне можно мой мы на над надо нам нас наш не нет ни но нужно о об он она они " +
    "от по под при про с со так там то только у уже чем что чтобы эта эти это этот я " +
    "agar bilan bir biz bizda bizning bormi bu emas esa ham har haqida kerak kim kimga men menga mening mumkin nega nima " +
    "qachon qanaqa qancha qanday qayerda qayerdan qaysi qilib shu siz sizda sizning uchun va yoki"
  ).split(" "),
);

const SHORT = 4;

/** What a question is about, in single words. */
export function wordsOf(question: string): string[] {
  const words = question.toLocaleLowerCase().match(/[\p{L}\p{N}]+/gu) ?? [];
  return [...new Set(words.filter((word) => word.length > 1 && !COMMON.has(word)))];
}

/** What a word can lose without becoming another one: "unlocking", "пароля", "принтеров", "рабочего". */
const ENDING = /(?:ing|ed|es|s|[аяоеыиуюьй]{1,3}|[аяоеыи](?:в|м|х|ми|го|му))$/;

/** Finds the words also with another ending: "unlock" is in "unlocking". Short ones have to stand alone. */
function finderOf(words: string[]): RegExp | null {
  const patterns = words.map((word) =>
    word.length < SHORT
      ? `${word}(?![\\p{L}\\p{N}])`
      : `${word.length > SHORT ? word.replace(ENDING, "") : word}[\\p{L}\\p{N}]*`,
  );
  return patterns.length ? new RegExp(`(?<![\\p{L}\\p{N}])(?:${patterns.join("|")})`, "giu") : null;
}

/** Markdown without its signs. The lines of a list or a table become sentences next to each other. */
export const plainText = (markdown: string) =>
  markdown
    .replace(/^#+\s.*$/gm, "")
    // The line between the head of a table and its rows.
    .replace(/^[\s|:-]*--[\s|:-]*$/gm, " ")
    .replace(/\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*_`>|]|^\s*(?:[-+]|\d+\.)\s/gm, " ")
    .replace(/\s+/g, " ")
    .trim();

export type Piece = { text: string; isMarked: boolean };

/** How far before the first word that was looked for an extract begins. */
const RUN_UP = 60;

/** A short extract that begins near the words somebody has looked for, cut up at these words. */
export function excerpt(markdown: string, words: string[], length = 400): Piece[] {
  const text = plainText(markdown);
  const finder = finderOf(words);
  const first = finder ? text.search(finder) : -1;
  // At the beginning of a word, and not at all if nearly everything would be shown anyway.
  const start = first > 2 * RUN_UP ? text.indexOf(" ", first - RUN_UP) + 1 : 0;
  const part = `${start > 0 ? "… " : ""}${text.slice(start, start + length)}`;
  if (!finder) return [{ text: part, isMarked: false }];
  const pieces: Piece[] = [];
  let at = 0;
  for (const match of part.matchAll(finder)) {
    if (match.index > at) pieces.push({ text: part.slice(at, match.index), isMarked: false });
    pieces.push({ text: match[0], isMarked: true });
    at = match.index + match[0].length;
  }
  if (at < part.length) pieces.push({ text: part.slice(at), isMarked: false });
  return pieces;
}
