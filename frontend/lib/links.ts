/** What a page of the application is about. The assistant writes such links into its answers. */
export type LinkKind = "task" | "client" | "document" | "run" | "page";

export function kindOfLink(href: string): LinkKind {
  if (/^\/tasks\/\d+/.test(href)) return "task";
  if (/^\/clients\/./.test(href)) return "client";
  if (/^\/knowledge\/./.test(href)) return "document";
  if (/^\/workflows\/runs\/./.test(href)) return "run";
  return "page";
}

const ID = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}";
const PAGE = new RegExp(
  "^/(?:" +
    [
      "tasks/\\d+",
      ...["clients", "knowledge", "chat", "workflows/runs"].map((list) => `${list}/${ID}`),
      "(?:chat|voice|tasks|clients|knowledge|activity|workflows|history|account)",
      "admin(?:/[\\w-]+)*",
    ].join("|") +
    ")(?:[?#].*)?$",
  "i",
);

/** Whether there can be such a page. A language model that knows a name but no address sometimes makes one up. */
export const isPage = (href: string) => PAGE.test(href);

/**
 * Only addresses of this application. "//evil.example" and "/\evil.example" lead somewhere else, and so
 * does "/" with a tab before the second slash: browsers leave out tabs and line breaks.
 */
export function isInternal(href: string): boolean {
  return /^\/(?![/\\])/.test(href.replace(/[\t\n\r]/g, ""));
}
