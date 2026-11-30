import "server-only";

import { API_URL } from "@/lib/api";

// Docker DNS is available only to Next.js on the server, never to the browser.
// A relative public base ("/api", proxied by next.config.ts) only works in the browser,
// so server-side fetches then fall back to the backend's direct address.
export const SERVER_API_URL = process.env.INTERNAL_API_URL || (API_URL.startsWith("/") ? "http://localhost:8012" : API_URL);
