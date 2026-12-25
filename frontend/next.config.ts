import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "http://localhost:8020";

const config: NextConfig = {
  output: "standalone",
  // Otherwise a lockfile in a folder further up decides where the finished server ends up.
  outputFileTracingRoot: __dirname,
  poweredByHeader: false,
  // Next.js would send the title after the page, except to search engines. Then the page has none for a moment.
  htmlLimitedBots: /.*/,
  // In production Nginx sends /api straight to the backend. During development
  // Next.js passes it on, so the browser only ever talks to one address.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
  experimental: {
    // Without this, a page that comes from the server and has one button loads every dialog and menu there is.
    optimizePackageImports: ["radix-ui"],
    // The assistant may work for up to ten minutes on one answer.
    proxyTimeout: 11 * 60 * 1000,
    // Next.js would cut uploads off at 10 MB. Our limit is 25 MB.
    middlewareClientMaxBodySize: "30mb",
  },
};

export default config;
