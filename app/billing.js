// Billing routes for app.verocontext.com: starting a subscription through Stripe's hosted Checkout, and hearing
// from Stripe. See billing/README.md.
//
// Authority is never decided here. A checkout is opened by the database AS THE CALLER, so the database's own rules
// say whether that person may pay for that company; an id in an address authorises nothing. The Stripe key and the
// webhook signing secret are bindings on the worker, placed by the deploy script from the key file. Sandbox only:
// a key that is not a test key switches every route here off, and a live event is refused.
export const STRIPE_VERSION = "2026-12-16.endive";   // the version these calls were written against; pinned so Stripe's defaults cannot move under us
const EVENTS = new Set(["checkout.session.completed", "customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted", "invoice.paid", "invoice.payment_failed"]);
const TOLERANCE = 300;                               // seconds: Stripe's own default for how old a signed event may be
const HAS_SUB = ["active", "trialing", "past_due", "unpaid", "paused"];

const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { "content-type": "application/json", "cache-control": "no-store", "x-content-type-options": "nosniff" } });
const text = (s, status = 200) => new Response(s, { status, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff" } });
const go = (to) => new Response(null, { status: 303, headers: { location: to, "cache-control": "no-store", "referrer-policy": "no-referrer" } });
const sorry = (cfg, msg, status = 400) => new Response(`<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex"><title>VeroContext billing</title><body style="font:16px/1.5 system-ui,sans-serif;max-width:34em;margin:12vh auto;padding:0 1em;color:#102941"><p>${msg}</p><p><a href="${cfg.ORIGIN}/#/billing">Back to Billing</a></p>`,
  { status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'", "x-robots-tag": "noindex", "x-content-type-options": "nosniff" } });

function form(o, pre = "", out = []) {
  for (const [k, v] of Object.entries(o)) {
    const key = pre ? `${pre}[${k}]` : k;
    if (v === null || v === undefined) continue;
    if (typeof v === "object") form(v, key, out); else out.push(encodeURIComponent(key) + "=" + encodeURIComponent(String(v)));
  }
  return out.join("&");
}
export const sandbox = (env) => typeof env.STRIPE_KEY === "string" && /^(rk|sk)_test_/.test(env.STRIPE_KEY);

export async function stripe(env, method, path, body, idem) {
  const h = { authorization: "Bearer " + env.STRIPE_KEY, "stripe-version": STRIPE_VERSION };
  if (body) h["content-type"] = "application/x-www-form-urlencoded";
  if (idem) h["idempotency-key"] = idem;
  let r, data = null;
  try { r = await fetch("https://api.stripe.com" + path, { method, headers: h, body: body ? form(body) : undefined }); data = await r.json(); } catch { return { ok: false, status: 0, data: null }; }
  return { ok: r.ok, status: r.status, data };
}
async function rpc(cfg, bearer, apikey, fn, args) {
  let r, data = null;
  try { r = await fetch(cfg.SUPA + "/rest/v1/rpc/" + fn, { method: "POST", headers: { apikey, authorization: "Bearer " + bearer, "content-type": "application/json" }, body: JSON.stringify(args) }); data = await r.json().catch(() => null); } catch { return { ok: false, status: 0, data: null }; }
  return { ok: r.ok, status: r.status, data };
}
const svc = (env, cfg, fn, args) => rpc(cfg, env.SUPABASE_SECRET, env.SUPABASE_SECRET, fn, args);

// 1. The signed-in payer asks to start. Answered with a short-lived ticket: an address on this site that redirects
// to Stripe. The person's token never goes into an address.
async function begin(req, env, cfg) {
  if ((req.headers.get("origin") || "") !== cfg.ORIGIN) return json({ ok: false }, 403);
  if (!sandbox(env)) return json({ ok: false, message: "Billing is not switched on yet." }, 503);
  const token = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!token) return json({ ok: false, message: "Please sign in again." }, 401);
  let b;
  try { b = await req.json(); } catch { return json({ ok: false, message: "Bad request." }, 400); }
  if (!/^[0-9a-f-]{36}$/.test(String(b.tenant_id || ""))) return json({ ok: false, message: "Bad request." }, 400);
  const r = await rpc(cfg, token, cfg.KEY, "billing_checkout_begin", { p_tenant: b.tenant_id });
  if (r.status === 401) return json({ ok: false, message: "Please sign in again." }, 401);
  if (!r.ok || typeof r.data !== "string") {
    const m = String((r.data || {}).message || "");
    if (/already has a subscription/.test(m)) return json({ ok: false, message: "This company already has a subscription." }, 409);
    return json({ ok: false, message: "Billing for this company is not yours to change." }, 403);
  }
  return json({ ok: true, go: "/billing/go/" + r.data });
}

// 2. The ticket, or a link we sent, becomes a Checkout on Stripe's own page.
async function checkout(env, cfg, op) {
  if (!sandbox(env)) return sorry(cfg, "Billing is not switched on yet.", 503);
  const t0 = await svc(env, cfg, "billing_ticket", { p_op: op });
  const t = t0.ok ? t0.data : null;
  if (!t) return sorry(cfg, "This link has expired. Open Billing and start again.", 410);
  if (HAS_SUB.includes(t.status)) return go(cfg.ORIGIN + "/#/billing");
  if (t.session_url && Date.parse(t.session_expires) - Date.now() > 10 * 60 * 1000) return go(t.session_url);      // asked twice: the same Checkout, and Stripe is not called again
  let cus = t.customer;
  if (!cus) {
    const c = await stripe(env, "POST", "/v1/customers", { name: t.payer_name, metadata: { vc_payer: t.payer } }, "vc-customer-" + t.payer);
    if (!c.ok || !c.data || !c.data.id || c.data.livemode) return sorry(cfg, "Stripe could not be reached. Nothing was charged. Please try again in a few minutes.", 502);
    cus = c.data.id;
    const s1 = await svc(env, cfg, "billing_save", { p_op: op, p_customer: cus, p_session: null, p_url: null, p_expires: null, p_livemode: false });
    if (!s1.ok) return sorry(cfg, "That could not be saved, so nothing was started. Please try again in a few minutes.", 500);
  }
  const pr = await stripe(env, "GET", "/v1/prices?active=true&lookup_keys[]=vc_company_monthly&lookup_keys[]=vc_setup");
  const by = {}; for (const p of ((pr.data || {}).data || [])) by[p.lookup_key] = p.id;
  if (!pr.ok || !by.vc_company_monthly || (t.setup_fee && !by.vc_setup)) return sorry(cfg, "The plan could not be found at Stripe. Nothing was charged. We have been told.", 502);
  const items = [{ price: by.vc_company_monthly, quantity: 1 }];
  if (t.setup_fee) items.push({ price: by.vc_setup, quantity: 1 });
  const s = await stripe(env, "POST", "/v1/checkout/sessions", {
    mode: "subscription", customer: cus, line_items: items, client_reference_id: t.record,
    metadata: { vc_subscription: t.record, vc_operation: t.op },
    subscription_data: { metadata: { vc_subscription: t.record }, billing_mode: { type: "flexible" } },
    billing_address_collection: "required", tax_id_collection: { enabled: true }, customer_update: { name: "auto", address: "auto" },
    success_url: cfg.ORIGIN + "/#/billing/waiting", cancel_url: cfg.ORIGIN + "/#/billing",
  }, "vc-checkout-" + t.op);
  if (!s.ok || !s.data || !s.data.url || s.data.livemode) return sorry(cfg, "Stripe could not start the checkout. Nothing was charged. Please try again in a few minutes.", 502);
  const s2 = await svc(env, cfg, "billing_save", { p_op: op, p_customer: null, p_session: s.data.id, p_url: s.data.url, p_expires: new Date((s.data.expires_at || 0) * 1000).toISOString(), p_livemode: false });
  if (!s2.ok) return sorry(cfg, "That could not be saved, so nothing was started. Please try again in a few minutes.", 500);
  return go(s.data.url);
}

async function link(env, cfg, token) {
  if (!sandbox(env)) return sorry(cfg, "Billing is not switched on yet.", 503);
  const r = await svc(env, cfg, "billing_link_begin", { p_token: token });
  if (!r.ok && /already has a subscription/.test(String((r.data || {}).message || ""))) return sorry(cfg, "This subscription has already been started. Sign in to see it.", 409);
  if (!r.ok || typeof r.data !== "string") return sorry(cfg, "This link is not valid.", 404);
  return checkout(env, cfg, r.data);
}

// Stripe's hosted portal: card, invoices, cancel at the end of the period. The same two steps as a checkout.
async function portalBegin(req, env, cfg) {
  if ((req.headers.get("origin") || "") !== cfg.ORIGIN) return json({ ok: false }, 403);
  if (!sandbox(env)) return json({ ok: false, message: "Billing is not switched on yet." }, 503);
  const token = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!token) return json({ ok: false, message: "Please sign in again." }, 401);
  let b;
  try { b = await req.json(); } catch { return json({ ok: false, message: "Bad request." }, 400); }
  if (!/^[0-9a-f-]{36}$/.test(String(b.tenant_id || ""))) return json({ ok: false, message: "Bad request." }, 400);
  const r = await rpc(cfg, token, cfg.KEY, "billing_portal_begin", { p_tenant: b.tenant_id });
  if (r.status === 401) return json({ ok: false, message: "Please sign in again." }, 401);
  if (!r.ok || typeof r.data !== "string") {
    if (/nothing at Stripe/.test(String((r.data || {}).message || ""))) return json({ ok: false, message: "There is nothing to manage yet. Start the subscription first." }, 409);
    return json({ ok: false, message: "Billing for this company is not yours to change." }, 403);
  }
  return json({ ok: true, go: "/billing/portal/" + r.data });
}
async function portal(env, cfg, op) {
  if (!sandbox(env)) return sorry(cfg, "Billing is not switched on yet.", 503);
  const t0 = await svc(env, cfg, "billing_portal_ticket", { p_op: op });
  const t = t0.ok ? t0.data : null;
  if (!t || !t.customer) return sorry(cfg, "This link has expired. Open Billing and try again.", 410);
  const body = { customer: t.customer, return_url: cfg.ORIGIN + "/#/billing" };
  if (t.configuration) body.configuration = t.configuration;
  const s = await stripe(env, "POST", "/v1/billing_portal/sessions", body, "vc-portal-" + t.op);
  if (!s.ok || !s.data || !s.data.url || s.data.livemode) return sorry(cfg, "Stripe could not be reached. Please try again in a few minutes.", 502);
  return go(s.data.url);
}

// Adding to the plan. Two steps, both read back from the database AS THE CALLER, so only the person who started
// an upgrade, and only while they are still the payer of a plan that can be added to, can see its price or confirm it.
async function upgradeItems(env, t) {
  const s = await stripe(env, "GET", "/v1/subscriptions/" + t.subscription);
  const pr = await stripe(env, "GET", "/v1/prices?active=true&lookup_keys[]=vc_deep_line&lookup_keys[]=vc_deep_line_3");
  if (!s.ok || !s.data || s.data.id !== t.subscription || s.data.livemode || !pr.ok) return null;
  const by = {}; for (const p of ((pr.data || {}).data || [])) by[p.lookup_key] = p;
  const items = []; let monthly = 0, currency = null;
  for (const [key, n] of [["vc_deep_line_3", t.packs], ["vc_deep_line", t.singles]]) {
    if (!n) continue;
    const price = by[key]; if (!price) return null;
    const have = ((s.data.items || {}).data || []).find((i) => (i.price || {}).id === price.id);
    const item = { price: price.id, quantity: (have ? Number(have.quantity) || 0 : 0) + n };
    if (have) item.id = have.id;
    items.push(item); monthly += (price.unit_amount || 0) * n; currency = price.currency;
  }
  return items.length ? { items, monthly, currency } : null;
}
async function callerOp(req, env, cfg) {
  if ((req.headers.get("origin") || "") !== cfg.ORIGIN) return { no: json({ ok: false }, 403) };
  if (!sandbox(env)) return { no: json({ ok: false, message: "Billing is not switched on yet." }, 503) };
  const token = (req.headers.get("authorization") || "").replace(/^Bearer\s+/i, "");
  if (!token) return { no: json({ ok: false, message: "Please sign in again." }, 401) };
  let b;
  try { b = await req.json(); } catch { return { no: json({ ok: false, message: "Bad request." }, 400) }; }
  return { token, b };
}
async function upgradePreview(req, env, cfg) {
  const c = await callerOp(req, env, cfg); if (c.no) return c.no;
  const n = Number(c.b.add);
  if (!/^[0-9a-f-]{36}$/.test(String(c.b.tenant_id || "")) || !Number.isInteger(n) || n < 1 || n > 99) return json({ ok: false, message: "Bad request." }, 400);
  const r = await rpc(cfg, c.token, cfg.KEY, "billing_upgrade_begin", { p_tenant: c.b.tenant_id, p_key: "deep_lines", p_add: n });
  if (!r.ok || typeof r.data !== "string") {
    const m = String((r.data || {}).message || "");
    if (/^too many/.test(m)) return json({ ok: false, message: "That is more product lines than you have left to follow in depth. Nothing was charged." }, 409);
    if (/bought a moment ago/.test(m)) return json({ ok: false, message: "An add-on was added a moment ago. To add another, wait two minutes. Nothing was charged." }, 409);
    return json({ ok: false, message: /cannot be added to just now/.test(m) ? "The plan cannot be added to just now. The subscription must be active, paid up and not set to end." : "Adding to this company's plan is not yours to do." }, /just now/.test(m) ? 409 : 403);
  }
  const t = (await rpc(cfg, c.token, cfg.KEY, "billing_upgrade_mine", { p_op: r.data })).data;
  if (!t || !t.subscription) return json({ ok: false, message: "The plan cannot be added to just now." }, 409);
  const u = await upgradeItems(env, t);
  if (!u) return json({ ok: false, message: "Stripe could not be reached. Nothing was charged." }, 502);
  const pv = await stripe(env, "POST", "/v1/invoices/create_preview", { subscription: t.subscription, subscription_details: { items: u.items, proration_behavior: "always_invoice", proration_date: t.proration_date } });
  if (!pv.ok || !pv.data || typeof pv.data.amount_due !== "number") return json({ ok: false, message: "Stripe could not work out the charge. Nothing was charged." }, 502);
  const cur = pv.data.currency || u.currency, monthly = u.monthly;
  const kept = await svc(env, cfg, "billing_upgrade_shown", { p_op: t.op, p_due: pv.data.amount_due, p_monthly: monthly, p_currency: cur, p_for: t.add + " product line" + (t.add === 1 ? "" : "s") });
  if (!kept.ok) return json({ ok: false, message: "The price could not be recorded, so nothing can be bought just now. Nothing was charged." }, 500);
  return json({ ok: true, op: t.op, add: t.add, packs: t.packs, singles: t.singles, currency: cur, due_today: pv.data.amount_due, monthly });   // every amount here is Stripe's, and what was shown is on record
}
async function upgradeConfirm(req, env, cfg) {
  const c = await callerOp(req, env, cfg); if (c.no) return c.no;
  if (!/^[0-9a-f-]{36}$/.test(String(c.b.op || ""))) return json({ ok: false, message: "Bad request." }, 400);
  const t = (await rpc(cfg, c.token, cfg.KEY, "billing_upgrade_mine", { p_op: c.b.op })).data;
  if (!t || !t.subscription) return json({ ok: false, message: "That offer has expired. Nothing was charged. Please start again." }, 410);
  if (c.b.ack !== true || t.shown_due === null || t.shown_due === undefined || Number(c.b.due) !== Number(t.shown_due) || Number(c.b.monthly) !== Number(t.shown_monthly))
    return json({ ok: false, message: "Nothing was charged. The price must be seen and agreed before anything is added: please look at it again." }, 409);
  const u = await upgradeItems(env, t);
  if (!u) return json({ ok: false, message: "Stripe could not be reached. Nothing was charged." }, 502);
  const s = await stripe(env, "POST", "/v1/subscriptions/" + t.subscription, { items: u.items, proration_behavior: "always_invoice", payment_behavior: "pending_if_incomplete", proration_date: t.proration_date, expand: ["latest_invoice"] }, "vc-upgrade-" + t.op);
  if (!s.ok || !s.data || s.data.id !== t.subscription) return json({ ok: false, message: "Stripe did not make the change. Nothing was charged." }, 502);
  if (s.data.pending_update) {                       // the card failed or the bank wants a confirmation: the change is NOT applied
    const inv = s.data.latest_invoice && typeof s.data.latest_invoice === "object" ? s.data.latest_invoice.hosted_invoice_url : null, pay = typeof inv === "string" && inv.startsWith("https://") ? inv : null;
    await svc(env, cfg, "billing_upgrade_close", { p_op: t.op, p_state: "failed", p_extra: { note: "payment not completed", ...(pay ? { pay_url: pay } : {}) } });
    return json({ ok: false, unpaid: true, pay_url: pay, message: "The payment did not go through, so nothing has been added. You can complete it on Stripe's invoice page." }, 402);
  }
  const a = await svc(env, cfg, "billing_apply", { p_event: null, p_type: "upgrade", p_sub: s.data });
  await svc(env, cfg, "billing_upgrade_close", { p_op: t.op, p_state: "done", p_extra: { note: a.ok ? String(a.data) : "paid at Stripe; our copy will follow from the webhook", acknowledged: true } });
  return json({ ok: true, applied: a.ok && a.data === "applied" });
}

// 3. Hearing from Stripe. The signature is checked on the raw body before anything else is looked at.
const hex = (s) => { if (!/^([0-9a-f]{2})+$/i.test(s)) return null; const a = new Uint8Array(s.length / 2); for (let i = 0; i < a.length; i++) a[i] = parseInt(s.substr(2 * i, 2), 16); return a; };
export async function signed(raw, header, secret, now = Date.now() / 1000) {
  let t = null; const v1 = [];
  for (const part of String(header || "").split(",")) { const i = part.indexOf("="); if (i < 0) continue; const k = part.slice(0, i).trim(), v = part.slice(i + 1).trim(); if (k === "t") t = v; else if (k === "v1") v1.push(v); }
  if (!t || !/^\d+$/.test(t) || !v1.length || !secret) return false;
  if (Math.abs(now - Number(t)) > TOLERANCE) return false;
  const enc = new TextEncoder(), key = await crypto.subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["verify"]);
  for (const v of v1) { const sig = hex(v); if (sig && await crypto.subtle.verify("HMAC", key, sig, enc.encode(t + "." + raw))) return true; }
  return false;
}
async function webhook(req, env, cfg) {
  if (!sandbox(env) || !env.STRIPE_WEBHOOK_SECRET) return text("billing is not switched on", 503);
  const raw = await req.text();
  if (!(await signed(raw, req.headers.get("stripe-signature"), env.STRIPE_WEBHOOK_SECRET))) return text("bad signature", 400);
  let ev;
  try { ev = JSON.parse(raw); } catch { return text("bad request", 400); }
  if (ev.livemode) return text("sandbox only", 400);
  if (!EVENTS.has(ev.type) || typeof ev.id !== "string") return text("ignored");
  const o = (ev.data || {}).object || {};
  let sid = ev.type.startsWith("customer.subscription.") ? o.id : (o.subscription || (((o.parent || {}).subscription_details || {}).subscription));
  if (sid && typeof sid === "object") sid = sid.id;
  if (typeof sid !== "string" || !/^sub_[A-Za-z0-9]+$/.test(sid)) return text("nothing to do");
  const s = await stripe(env, "GET", "/v1/subscriptions/" + sid);          // never the copy in the event: what Stripe says now
  if (!s.ok || !s.data || s.data.id !== sid) return text("stripe could not be read", 500);
  const md = s.data.metadata || {};
  if (md.vc_signup && !md.vc_subscription && cfg.signupPaid) {             // a payment that came before its company: the sign-up page's paid choice
    const out = await cfg.signupPaid(env, cfg, ev, s.data);
    return out === null ? text("not saved", 500) : text(out);
  }
  const r = await svc(env, cfg, "billing_apply", { p_event: ev.id, p_type: ev.type, p_sub: s.data });
  if (!r.ok || typeof r.data !== "string") return text("not saved", 500);  // includes "our record is not there yet": Stripe sends it again
  return text(r.data);
}

export async function billingRoute(req, env, url, cfg) {
  const p = url.pathname;
  if (p === "/api/billing/checkout" && req.method === "POST") return begin(req, env, cfg);
  if (p === "/api/billing/webhook" && req.method === "POST") return webhook(req, env, cfg);
  if (p === "/api/billing/portal" && req.method === "POST") return portalBegin(req, env, cfg);
  if (p === "/api/billing/upgrade" && req.method === "POST") return upgradePreview(req, env, cfg);
  if (p === "/api/billing/upgrade/confirm" && req.method === "POST") return upgradeConfirm(req, env, cfg);
  let m;
  if (req.method === "GET" && (m = /^\/billing\/go\/([0-9a-f-]{36})$/.exec(p))) return checkout(env, cfg, m[1]);
  if (req.method === "GET" && (m = /^\/billing\/portal\/([0-9a-f-]{36})$/.exec(p))) return portal(env, cfg, m[1]);
  if (req.method === "GET" && (m = /^\/pay\/([0-9a-f]{48})$/.exec(p))) return link(env, cfg, m[1]);
  return null;
}
