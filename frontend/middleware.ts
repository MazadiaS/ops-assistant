import { NextResponse, type NextRequest } from "next/server";

import { isLanguage, LANGUAGE_COOKIE, LANGUAGE_HEADER, preferredLanguage } from "@/lib/languages";
import { SESSION_HINT } from "@/lib/session-hint";

const PUBLIC = /^\/(login|invite|reset)(\/|$)/;

export function middleware(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const isSignedIn = request.cookies.has(SESSION_HINT);
  const goTo = (path: string) => NextResponse.redirect(new URL(path, request.url));

  // Everybody arrives at "/". Whoever is signed in goes on to work, and the others see what this is.
  // "/en", "/ru" and "/uz" show that to everybody.
  const hasLanding = process.env.LANDING_PAGE !== "off";
  const named = pathname.slice(1);
  if (pathname === "/" && isSignedIn) return goTo("/chat");
  if (pathname === "/" && !hasLanding) return goTo("/login");
  if (isLanguage(named) && !hasLanding) return goTo("/");
  const isLanding = pathname === "/" || isLanguage(named);

  if (!isSignedIn && !isLanding && !PUBLIC.test(pathname))
    return goTo(`/login?${new URLSearchParams({ next: pathname + search })}`);

  const nonce = btoa(crypto.randomUUID());
  const policy = contentSecurityPolicy(nonce, request.headers.get("host") ?? "");
  const headers = new Headers(request.headers);
  // Next.js reads the nonce from here and puts it on its own scripts.
  headers.set("Content-Security-Policy", policy);
  headers.set("x-nonce", nonce);
  // The address of a start page says it. Else it is what was last chosen here, or what the browser prefers.
  const known = [named, request.cookies.get(LANGUAGE_COOKIE)?.value].find(isLanguage);
  headers.set(LANGUAGE_HEADER, known ?? preferredLanguage(request.headers.get("accept-language")));

  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  response.headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
  response.headers.set("X-Content-Type-Options", "nosniff");
  response.headers.set("X-Frame-Options", "DENY");
  response.headers.set("Permissions-Policy", "camera=(), microphone=(self), geolocation=()");
  return response;
}

function contentSecurityPolicy(nonce: string, host: string): string {
  const development = process.env.NODE_ENV !== "production";
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${development ? " 'unsafe-eval'" : ""}`,
    // Animations set inline styles, also in the HTML that comes from the server.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "media-src 'self' blob:",
    // Not every browser counts a WebSocket to the same host as 'self'.
    `connect-src 'self' ws://${host} wss://${host}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

export const config = {
  // Not for the API (large uploads must not pass through here) and static files.
  matcher: ["/((?!api/|_next/static|_next/image|worklets/|landing/|icon.svg|robots.txt).*)"],
};
