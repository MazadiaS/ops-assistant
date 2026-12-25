/**
 * The end of a Markdown text that is still arriving. Signs whose second half is missing would be shown as
 * they are for a moment, and then jump: "[#1042](/tas" is already the link that it is going to be, without
 * an address, and "**Har" is bold.
 */
export function tidyEnd(text: string): string {
  if (isInCode(text)) return text;
  const start = text.lastIndexOf("\n\n") + 1;
  const [before, last] = [text.slice(0, start), text.slice(start)];
  const withoutLink = last
    .replace(/\[([^[\]\n]*)\]\([^()\n]*$/, "$1")
    .replace(/\[([^[\]\n]*)\]?$/, "$1")
    // Half of "**", at the beginning or at the end of something bold.
    .replace(/(?<!\*)\*$/, "");
  const isBoldOpen = withoutLink.split("**").length % 2 === 0;
  if (!isBoldOpen) return before + withoutLink;
  return before + (/\*\*\s*$/.test(withoutLink) ? withoutLink.replace(/\*\*\s*$/, "") : `${withoutLink}**`);
}

const isInCode = (text: string) => (text.match(/^\s*```/gm)?.length ?? 0) % 2 === 1;
