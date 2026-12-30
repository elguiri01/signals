// Sign-up routes on the app's worker: the early-access form's submission, confirming an address and unsubscribing.
// The record of people is written with the secret key, which only this worker holds; no browser can read it.
// Every decision (terms published, acceptance given, limits, switches) is the database's, in signup_submit.

const HOME = "https://verocontext.com";
const json = (o, status = 200, extra = {}) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff", ...extra } });
const cors = { "access-control-allow-origin": HOME, "access-control-allow-methods": "POST, OPTIONS", "access-control-allow-headers": "content-type", "access-control-max-age": "600", vary: "origin" };
const page = (title, body, status = 200) => new Response(
  `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><title>${title} · VeroContext</title>` +
  `<body style="font:16px/1.6 system-ui,sans-serif;color:#102941;background:#FAF7F0;max-width:32em;margin:14vh auto;padding:0 1.2em"><h1 style="font-size:1.5em;margin:0 0 .5em">${title}</h1>${body}` +
  `<p style="margin-top:2.5em;font-size:.8em;color:#607287">VeroContext · Galena Hall Consulting Ltd</p></body></html>`,
  { status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer", "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'" } });

async function svc(env, cfg, fn, args) {
  let r, data = null;
  try { r = await fetch(cfg.SUPA + "/rest/v1/rpc/" + fn, { method: "POST", headers: { apikey: env.SUPABASE_SECRET, authorization: "Bearer " + env.SUPABASE_SECRET, "content-type": "application/json" }, body: JSON.stringify(args) }); data = await r.json().catch(() => null); }
  catch { return { ok: false, status: 0, data: null }; }
  return { ok: r.ok, status: r.status, data };
}

// The network a submission came from, as a one-way mark: enough to count submissions, not to say where anyone is.
async function network(req, env) {
  const ip = req.headers.get("cf-connecting-ip") || "";
  if (!ip || !env.SUPABASE_SECRET) return null;
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("network:" + ip + ":" + env.SUPABASE_SECRET));
  return [...new Uint8Array(d)].slice(0, 16).map((b) => b.toString(16).padStart(2, "0")).join("");
}

const WHY = {
  email: [400, "That does not look like an email address."],
  accept_needed: [400, "Please tick the box to accept the terms and the privacy policy."],
  stale_form: [409, "This page is out of date. Please reload it and try again."],
  too_many: [429, "That is too many tries for today. Please try again tomorrow."],
  terms_not_published: [503, "This is not open yet."],
  closed: [503, "This is not open yet."],
};

async function earlyAccess(req, env, cfg) {
  if ((req.headers.get("origin") || "") !== HOME) return json({ ok: false }, 403);
  let b;
  try { b = await req.json(); } catch { return json({ ok: false, message: "Bad request." }, 400, cors); }
  if (b.company_site) return json({ ok: true }, 200, cors);                 // a field people never see: only a bot fills it in
  const r = await svc(env, cfg, "signup_submit", { p: { form: "early_access", email: String(b.email || "").slice(0, 220), accept: b.accept === true, wording: String(b.wording || "").slice(0, 20), network: await network(req, env) } });
  if (!r.ok || !r.data) return json({ ok: false, message: "That did not go through. Please try again." }, 502, cors);
  if (r.data.ok) return json({ ok: true }, 200, cors);                      // the same answer whether or not the address was known
  const [status, message] = WHY[r.data.why] || [400, "That did not go through."];
  return json({ ok: false, message }, status, cors);
}

async function confirm(req, env, cfg, token) {
  if (!/^[0-9a-f]{64}$/.test(token)) return page("That link is not right", "<p>Please use the link in the email exactly as it was sent.</p>", 404);
  if (req.method === "GET") return page("Confirm your address",                    // a button, not the link itself: programs that open links in email must not confirm for anyone
    `<p>Press the button to confirm that this address is yours and that you asked to hear from VeroContext.</p><form method="post"><button style="font:inherit;padding:.7em 1.2em;background:#102941;color:#FAF7F0;border:0;border-radius:2px;cursor:pointer">Confirm my address</button></form>`);
  const r = await svc(env, cfg, "signup_confirm", { p_token: token });
  if (!r.ok) return page("That did not go through", "<p>Please try the link again in a moment.</p>", 502);
  return r.data === true ? page("Your address is confirmed", "<p>Thank you. We will write to you as we said.</p>") : page("That link is not right", "<p>Please use the link in the email exactly as it was sent.</p>", 404);
}

async function unsubscribe(req, env, cfg, token) {
  if (!/^[0-9a-f]{64}$/.test(token)) return page("That link is not right", "<p>Please use the link in the email exactly as it was sent.</p>", 404);
  const r = await svc(env, cfg, "signup_unsubscribe", { p_token: token });           // one click: the link itself does it, and so does a mail program's own unsubscribe button
  if (req.method === "POST") return new Response(null, { status: r.ok && r.data === true ? 200 : r.ok ? 404 : 502 });
  if (!r.ok) return page("That did not go through", "<p>Please try the link again in a moment.</p>", 502);
  return r.data === true ? page("You are unsubscribed", "<p>We will not email this address again.</p>") : page("That link is not right", "<p>Please use the link in the email exactly as it was sent.</p>", 404);
}

export async function signupRoute(req, env, url, cfg) {
  const p = url.pathname, m = req.method;
  if (p === "/api/early-access") return m === "OPTIONS" ? new Response(null, { status: 204, headers: cors }) : m === "POST" ? earlyAccess(req, env, cfg) : null;
  let t = /^\/confirm\/([^/]+)$/.exec(p);
  if (t && (m === "GET" || m === "POST")) return confirm(req, env, cfg, t[1]);
  t = /^\/unsubscribe\/([^/]+)$/.exec(p);
  if (t && (m === "GET" || m === "POST")) return unsubscribe(req, env, cfg, t[1]);
  return null;
}
