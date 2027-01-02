// app.verocontext.com: the sign-in page. Static: the page, its script and the icons. All data access is between
// the browser and Supabase, under the database's row-level rules.
import page from "./index.html";
import script from "./app.js.txt";
import { SVG, ICO } from "./icons.js";
import { billingRoute } from "./billing.js";
import { signupRoute, signupPaid } from "./signup.js";
import { youtubeRoute } from "./youtube.js";
import startPage from "./start.html";
import startScript from "./start.js.txt";

const SUPA = "__SUPABASE_URL__", KEY = "__SUPABASE_KEY__";
const SECURITY = {
  "content-security-policy": `default-src 'none'; script-src 'self'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self' ${SUPA}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`,
  "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "x-frame-options": "DENY",
  "strict-transport-security": "max-age=15552000", "x-robots-tag": "noindex", "cache-control": "no-store",
};
const send = (body, type, extra = {}) => new Response(body, { headers: { "content-type": type, ...SECURITY, ...extra } });

const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff" } });
const SWITCHES = ["is_admin", "can_answer", "can_verify", "can_engage", "can_approve"];

// Invite a person to a company. Authority is not decided here: the invitation is written to the database AS THE
// CALLER, so the database's own rules say whether they may invite to that company. Only if that succeeds is the
// secret key used, for the one thing a browser cannot do: create the sign-in account and send the invitation email.
async function invite(req, env) {
  const token = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!token) return json({ ok: false, message: "Please sign in again." }, 401);
  let b;
  try { b = await req.json(); } catch { return json({ ok: false, message: "Bad request." }, 400); }
  const email = String(b.email || "").trim().toLowerCase();
  if (email.length > 200 || !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) return json({ ok: false, message: "That does not look like an email address." }, 400);
  if (!/^[0-9a-f-]{36}$/.test(String(b.tenant_id || ""))) return json({ ok: false, message: "Bad request." }, 400);
  const asCaller = { apikey: KEY, authorization: "Bearer " + token, "content-type": "application/json" };
  const who = await fetch(SUPA + "/auth/v1/user", { headers: asCaller });
  if (!who.ok) return json({ ok: false, message: "Please sign in again." }, 401);
  const uid = (await who.json()).id;
  const row = { tenant_id: b.tenant_id, email, display_name: String(b.display_name || "").slice(0, 80), invited_by: uid };
  for (const k of SWITCHES) row[k] = b[k] === true;
  const ins = await fetch(SUPA + "/rest/v1/invite", { method: "POST", headers: { ...asCaller, prefer: "return=minimal" }, body: JSON.stringify(row) });
  if (ins.status === 409) return json({ ok: false, message: "That address already has an open invitation to this company." }, 409);
  if (!ins.ok) return json({ ok: false, message: "You are not allowed to invite people to this company." }, 403);
  const secret = { apikey: env.SUPABASE_SECRET, authorization: "Bearer " + env.SUPABASE_SECRET, "content-type": "application/json" };
  const sent = await fetch(SUPA + "/auth/v1/invite?redirect_to=" + encodeURIComponent("https://app.verocontext.com/"), { method: "POST", headers: secret, body: JSON.stringify({ email }) });
  return json({ ok: true, emailed: sent.ok });           // not ok here means the address already has an account
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === "/api/invite" && req.method === "POST") {
      if ((req.headers.get("origin") || "") !== "https://app.verocontext.com") return json({ ok: false }, 403);
      return invite(req, env);
    }
    const billed = await billingRoute(req, env, url, { SUPA, KEY, ORIGIN: "https://app.verocontext.com", signupPaid });
    if (billed) return billed;
    const joined = await signupRoute(req, env, url, { SUPA, KEY });
    if (joined) return joined;
    const tube = await youtubeRoute(req, env, url, { SUPA, KEY });
    if (tube) return tube;
    if (req.method !== "GET" && req.method !== "HEAD") return new Response("Method not allowed", { status: 405 });
    if (url.pathname === "/") return send(page, "text/html; charset=utf-8");
    // The sign-up page. No link leads here, it is marked not to be indexed, and its submit route refuses while sign-up is closed.
    if (url.pathname === "/start") return send(startPage, "text/html; charset=utf-8", { "content-security-policy": "default-src 'none'; script-src 'self' https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self' https:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" });
    if (url.pathname === "/start.js") return send(startScript, "application/javascript; charset=utf-8");
    if (url.pathname === "/app.js") return send(script, "application/javascript; charset=utf-8");
    if (url.pathname === "/favicon.svg") return send(SVG, "image/svg+xml", { "cache-control": "public, max-age=604800" });
    if (url.pathname === "/favicon.ico") return send(Uint8Array.from(atob(ICO), (c) => c.charCodeAt(0)), "image/png", { "cache-control": "public, max-age=604800" });
    if (url.pathname === "/robots.txt") return send("User-agent: *\nDisallow: /\n", "text/plain");
    return new Response("Not found", { status: 404, headers: { "content-type": "text/plain" } });
  },
};
