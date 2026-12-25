const HOME = "/chat";

/** Where to go after signing in. Only ever a page of this portal, whatever the address says. */
export function safeNext(next: string | undefined, origin: string): string {
  if (!next) return HOME;
  try {
    // Parsed the way the browser will do it, so tricks such as "//evil.example" or "/\evil.example" are seen.
    const target = new URL(next, origin);
    const page = target.pathname + target.search + target.hash;
    // And once more, because the browser parses the result again: "/.//evil.example" is "//evil.example" by now.
    const isOurs = target.origin === origin && new URL(page, origin).origin === origin;
    return isOurs && !target.pathname.startsWith("/login") ? page : HOME;
  } catch {
    return HOME;
  }
}
