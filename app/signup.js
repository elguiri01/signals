// Sign-up routes on the app's worker: the early-access form's submission, confirming an address and unsubscribing.
// The record of people is written with the secret key, which only this worker holds; no browser can read it.
// Every decision (terms published, acceptance given, limits, switches) is the database's, in signup_submit.

import { stripe, sandbox } from "./billing.js";

const HOME = "https://verocontext.com", APP = "https://app.verocontext.com";
const NEVER = /\.(test|example|invalid|localhost)$|@example\.(com|org|net)$/;      // an address that is never handed to a mail service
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
  closed: [503, "Sign-up is not open yet."],
  choice: [400, "Choose the free check or the subscription."],
  name: [400, "Please give your name."],
  company: [400, "Please give your company's name."],
  website: [400, "That does not look like a website address. For example: yourcompany.com"],
  domain: [400, "For a free check your email address must be at your website's own domain, so that nobody runs a check on someone else's website. You can choose Subscribe instead, which has no such rule."],
  site_down: [400, "We could not reach that website. Please check the address and try again."],
  has_account: [409, "That address already has an account. Sign in at app.verocontext.com."],
};

// Does the website answer? Asked only for a host name the database has already checked the shape of, and only
// after the submission has passed every other rule and been counted against the limits.
async function siteAnswers(host) {
  for (const scheme of ["https://", "http://"]) {
    try {
      const r = await fetch(scheme + host + "/", { method: "GET", redirect: "follow", signal: AbortSignal.timeout(8000), headers: { "user-agent": "VeroContextBot/0.1 (+https://verocontext.com; checking that a website given at sign-up answers)" } });
      if (r.status < 500) return true;
    } catch { /* try the next */ }
  }
  return false;
}

// A sign-in link by email: an invitation for a new address, an ordinary link for one that already has an account.
export async function signInLink(env, cfg, email) {
  if (NEVER.test(email)) return false;
  const secret = { apikey: env.SUPABASE_SECRET, authorization: "Bearer " + env.SUPABASE_SECRET, "content-type": "application/json" };
  try {
    const a = await fetch(cfg.SUPA + "/auth/v1/invite?redirect_to=" + encodeURIComponent(APP + "/"), { method: "POST", headers: secret, body: JSON.stringify({ email }) });
    if (a.ok) return true;
    const b = await fetch(cfg.SUPA + "/auth/v1/otp?redirect_to=" + encodeURIComponent(APP + "/"), { method: "POST", headers: { apikey: cfg.KEY, "content-type": "application/json" }, body: JSON.stringify({ email, create_user: false }) });
    return b.ok;
  } catch { return false; }
}

const corsFor = (req) => { const o = req.headers.get("origin") || ""; return { ...cors, "access-control-allow-origin": o === APP ? APP : HOME, "access-control-allow-methods": "GET, POST, OPTIONS" }; };

async function signup(req, env, cfg) {
  const o = req.headers.get("origin") || "";
  if (o !== HOME && o !== APP) return json({ ok: false }, 403);
  const h = corsFor(req);
  let b;
  try { b = await req.json(); } catch { return json({ ok: false, message: "Bad request." }, 400, h); }
  if (b.fax) return json({ ok: true }, 200, h);                              // a field people never see: only a bot fills it in
  const cut = (v, n) => String(v || "").slice(0, n);
  const p = { form: "signup", choice: cut(b.choice, 8), email: cut(b.email, 220), name: cut(b.name, 130), company: cut(b.company, 130), website: cut(b.website, 220), accept: b.accept === true, news: b.news === true, wording: cut(b.wording, 20), network: await network(req, env) };
  const refuse = (d) => { const [status, message] = WHY[(d || {}).why] || [400, "That did not go through."]; return json({ ok: false, message, why: (d || {}).why }, status, h); };
  const first = await svc(env, cfg, "signup_submit", { p: { ...p, check_only: true } });
  if (!first.ok || !first.data) return json({ ok: false, message: "That did not go through. Please try again." }, 502, h);
  if (!first.data.ok) return refuse(first.data);
  if (p.choice === "paid" && !sandbox(env)) return json({ ok: false, message: "Payment is not switched on yet." }, 503, h);
  const r = await svc(env, cfg, "signup_submit", { p: { ...p, site_answers: await siteAnswers(first.data.host) } });
  if (!r.ok || !r.data) return json({ ok: false, message: "That did not go through. Please try again." }, 502, h);
  if (!r.data.ok) return refuse(r.data);
  if (p.choice === "paid") {
    const op = await svc(env, cfg, "signup_checkout_begin", { p_person: r.data.person });
    if (!op.ok || typeof op.data !== "string") return json({ ok: false, message: "That did not go through. Please try again." }, 502, h);
    return json({ ok: true, go: "/signup/pay/" + op.data }, 200, h);
  }
  const emailed = await signInLink(env, cfg, p.email.trim().toLowerCase());
  if (emailed) await svc(env, cfg, "signup_link_sent", { p_person: r.data.person });
  return json({ ok: true, next: "email" }, 200, h);
}

// The paid choice: a ticket of ours that becomes a Checkout on Stripe's own page. The Checkout names the sign-up
// record and no company, because there is no company until Stripe says the payment succeeded.
async function pay(env, cfg, op) {
  if (!/^[0-9a-f-]{36}$/.test(op)) return page("That link is not right", "<p>Please start again from the sign-up page.</p>", 404);
  if (!sandbox(env)) return page("Payment is not switched on yet", "<p>Nothing was charged.</p>", 503);
  const t0 = await svc(env, cfg, "signup_checkout_ticket", { p_op: op }), t = t0.ok ? t0.data : null;
  if (!t) return page("This link has expired", "<p>Nothing was charged. Please start again from the sign-up page.</p>", 410);
  const to = (u) => new Response(null, { status: 303, headers: { location: u, "cache-control": "no-store", "referrer-policy": "no-referrer" } });
  if (t.has_company) return to(APP + "/");
  if (t.session_url && Date.parse(t.session_expires) - Date.now() > 10 * 60 * 1000) return to(t.session_url);       // asked twice: the same Checkout
  const sorry = page("Stripe could not be reached", "<p>Nothing was charged. Please try again in a few minutes.</p>", 502);
  let cus = t.customer;
  if (!cus) {
    const c = await stripe(env, "POST", "/v1/customers", { name: t.company, email: t.email, metadata: { vc_signup: t.person } }, "vc-signup-customer-" + t.person);
    if (!c.ok || !c.data || !c.data.id || c.data.livemode) return sorry;
    cus = c.data.id;
    const s1 = await svc(env, cfg, "signup_checkout_save", { p_op: op, p_customer: cus, p_session: null, p_url: null, p_expires: null });
    if (!s1.ok) return sorry;
  }
  const pr = await stripe(env, "GET", "/v1/prices?active=true&lookup_keys[]=vc_company_monthly&lookup_keys[]=vc_setup");
  const by = {}; for (const x of ((pr.data || {}).data || [])) by[x.lookup_key] = x.id;
  if (!pr.ok || !by.vc_company_monthly || (t.setup_fee && !by.vc_setup)) return sorry;
  const items = [{ price: by.vc_company_monthly, quantity: 1 }];
  if (t.setup_fee) items.push({ price: by.vc_setup, quantity: 1 });
  const s = await stripe(env, "POST", "/v1/checkout/sessions", {
    mode: "subscription", customer: cus, line_items: items, client_reference_id: t.person,
    metadata: { vc_signup: t.person, vc_signup_checkout: t.op },
    subscription_data: { metadata: { vc_signup: t.person }, billing_mode: { type: "flexible" } },
    billing_address_collection: "required", tax_id_collection: { enabled: true }, customer_update: { name: "auto", address: "auto" },
    success_url: t.free_check ? APP + "/?subscribed=1" : APP + "/start?paid=1", cancel_url: t.free_check ? APP + "/" : APP + "/start?left=1&way=paid",
  }, "vc-signup-checkout-" + t.op);
  if (!s.ok || !s.data || !s.data.url || s.data.livemode) return sorry;
  const s2 = await svc(env, cfg, "signup_checkout_save", { p_op: op, p_customer: null, p_session: s.data.id, p_url: s.data.url, p_expires: new Date((s.data.expires_at || 0) * 1000).toISOString() });
  if (!s2.ok) return sorry;
  return to(s.data.url);
}

// Called by the webhook for a subscription that names a sign-up record. Returns the words to answer Stripe with,
// or null to have Stripe send the event again.
export async function signupPaid(env, cfg, ev, sub) {
  const r = await svc(env, cfg, "signup_paid", { p_event: ev.id, p_type: ev.type, p_sub: sub });
  if (!r.ok || !r.data || typeof r.data.result !== "string") return null;
  if (r.data.tenant && r.data.send_link && await signInLink(env, cfg, r.data.email)) await svc(env, cfg, "signup_link_sent", { p_person: sub.metadata.vc_signup });
  return r.data.result;
}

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
  if (p === "/api/signup") return m === "OPTIONS" ? new Response(null, { status: 204, headers: corsFor(req) }) : m === "POST" ? signup(req, env, cfg) : null;
  if (p === "/api/signup/state" && m === "GET") { const r = await svc(env, cfg, "signup_state", {}); return r.ok && r.data ? json(r.data, 200, corsFor(req)) : json({}, 502, corsFor(req)); }
  let t = /^\/signup\/pay\/([^/]+)$/.exec(p);
  if (t && m === "GET") return pay(env, cfg, t[1]);
  t = /^\/confirm\/([^/]+)$/.exec(p);
  if (t && (m === "GET" || m === "POST")) return confirm(req, env, cfg, t[1]);
  t = /^\/unsubscribe\/([^/]+)$/.exec(p);
  if (t && (m === "GET" || m === "POST")) return unsubscribe(req, env, cfg, t[1]);
  return null;
}
