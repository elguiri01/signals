// verocontext.com: the homepage, and the early-access list. No framework, no build step beyond site/build.py.
import page from "./index.html";

const HEADERS = {
  "content-type": "text/html; charset=utf-8",
  "cache-control": "public, max-age=300",
  "x-content-type-options": "nosniff",
  "referrer-policy": "strict-origin-when-cross-origin",
  "x-frame-options": "DENY",
  "strict-transport-security": "max-age=15552000",
};
const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json", "cache-control": "no-store" } });

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.hostname !== "verocontext.com") return Response.redirect("https://verocontext.com" + (url.hostname.endsWith("verocontext.com") ? url.pathname : "/"), 301);   // www, and the former name fontavera.com
    if (url.pathname === "/" && (req.method === "GET" || req.method === "HEAD")) return new Response(req.method === "HEAD" ? null : page, { headers: HEADERS });
    if (url.pathname === "/robots.txt") return new Response("User-agent: *\nAllow: /\n", { headers: { "content-type": "text/plain" } });
    if (url.pathname === "/early-access" && req.method === "POST") {
      let b;
      try { b = await req.json(); } catch { return json({ ok: false }, 400); }
      if (b.company_site) return json({ ok: true });                       // a field people never see: only a bot fills it in
      const email = String(b.email || "").trim().toLowerCase();
      if (email.length > 200 || !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) return json({ ok: false }, 400);
      const key = "ea:" + email;
      if (!(await env.LIST.get(key))) await env.LIST.put(key, JSON.stringify({ email, at: new Date().toISOString() }));   // the address and the time, nothing else
      return json({ ok: true });
    }
    return new Response("Not found", { status: 404, headers: { "content-type": "text/plain" } });
  },
};
