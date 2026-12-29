import { loadEnvConfig } from "@next/env";
import type { NextConfig } from "next";
import { resolve } from "node:path";

// Share the repository-root .env with Compose and FastAPI.
// Keep secrets out of nextConfig.env, which would expose them to the browser.
// Next has already loaded the frontend directory; reload from the shared root.
loadEnvConfig(resolve(__dirname, ".."), process.env.NODE_ENV === "development", console, true);

const nextConfig: NextConfig = {
  // `next build` emits a self-contained server (.next/standalone) for the production image; dev is unaffected.
  output: "standalone",
  // Loopback browsers may use either hostname when the dev server binds inside Docker;
  // trycloudflare.com covers sharing the dev server through a Cloudflare quick tunnel.
  allowedDevOrigins: ["localhost", "127.0.0.1", "*.trycloudflare.com", "reseller-dispersed-swell.ngrok-free.dev"],
  // The browser calls /api/* on the site's own origin and Next.js forwards it to FastAPI,
  // so one public URL serves both and the host-only session cookie works through a tunnel.
  // `||` (not `??`): the shared .env may define INTERNAL_API_URL as an empty value.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.INTERNAL_API_URL || "http://localhost:8012"}/:path*` }];
  },
  // Three assessment screenshots may total 15 MB plus multipart overhead.
  experimental: { proxyClientMaxBodySize: "16mb" },
  // Hide the floating Next.js "N" dev-tools badge; build and runtime errors still show their overlay.
  devIndicators: false,
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
