// app.verocontext.com: the sign-in page. Static: the page, its script and the icons. All data access is between
// the browser and Supabase, under the database's row-level rules.
import page from "./index.html";
import script from "./app.js.txt";
import { SVG, ICO } from "./icons.js";

const SUPA = "__SUPABASE_URL__";
const SECURITY = {
  "content-security-policy": `default-src 'none'; script-src 'self'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src ${SUPA}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
  "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "x-frame-options": "DENY",
  "strict-transport-security": "max-age=15552000", "x-robots-tag": "noindex", "cache-control": "no-store",
};
const send = (body, type, extra = {}) => new Response(body, { headers: { "content-type": type, ...SECURITY, ...extra } });

export default {
  async fetch(req) {
    const url = new URL(req.url);
    if (req.method !== "GET" && req.method !== "HEAD") return new Response("Method not allowed", { status: 405 });
    if (url.pathname === "/") return send(page, "text/html; charset=utf-8");
    if (url.pathname === "/app.js") return send(script, "application/javascript; charset=utf-8");
    if (url.pathname === "/favicon.svg") return send(SVG, "image/svg+xml", { "cache-control": "public, max-age=604800" });
    if (url.pathname === "/favicon.ico") return send(Uint8Array.from(atob(ICO), (c) => c.charCodeAt(0)), "image/png", { "cache-control": "public, max-age=604800" });
    if (url.pathname === "/robots.txt") return send("User-agent: *\nDisallow: /\n", "text/plain");
    return new Response("Not found", { status: 404, headers: { "content-type": "text/plain" } });
  },
};
