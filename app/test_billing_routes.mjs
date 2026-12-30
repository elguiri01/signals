// The billing routes, called as the worker calls them, against the real database (the test company only) with
// Stripe replaced by a stand-in. Run by tools/test_billing_routes.py, which sets the company up and puts it back.
// Nothing here reaches Stripe: any request to api.stripe.com is answered from memory.
import { createHmac, randomUUID, webcrypto } from "node:crypto";
if (!globalThis.crypto) globalThis.crypto = webcrypto;
const { billingRoute } = await import("./billing.js");

const E = process.env, SUPA = E.VC_SUPA, KEY = E.VC_KEY, SECRET = E.VC_SECRET, T = E.VC_TENANT, OTHER = E.VC_OTHER, TOK = JSON.parse(E.VC_TOKENS), LINK = E.VC_LINK;
const ORIGIN = "https://app.verocontext.com", cfg = { SUPA, KEY, ORIGIN }, WH = "whsec_local_test_only";
const env = { SUPABASE_SECRET: SECRET, STRIPE_KEY: "rk_test_local_stand_in", STRIPE_WEBHOOK_SECRET: WH };
let pass = 0, fail = 0;
const check = (name, ok, detail) => { ok ? pass++ : fail++; console.log((ok ? "  ok    " : "  FAIL  ") + name + (!ok && detail !== undefined ? " | " + JSON.stringify(detail).slice(0, 400) : "")); };

// ---- the stand-in for Stripe
const real = globalThis.fetch, S = { calls: [], idem: {}, subs: {}, n: 0, down: false };
globalThis.fetch = async (u, o = {}) => {
  const url = String(u);
  if (!url.startsWith("https://api.stripe.com")) return real(u, o);
  const path = url.slice("https://api.stripe.com".length), method = o.method || "GET", body = Object.fromEntries(new URLSearchParams(o.body || "")), key = (o.headers || {})["idempotency-key"];
  S.calls.push({ method, path, body, key, version: (o.headers || {})["stripe-version"] });
  const out = (j, status = 200) => new Response(JSON.stringify(j), { status, headers: { "content-type": "application/json" } });
  if (S.down) return out({ error: { message: "down" } }, 500);
  if (key && S.idem[key]) return out(S.idem[key]);
  let j;
  if (method === "POST" && path === "/v1/customers") j = { id: "cus_test_" + (++S.n), livemode: false };
  else if (method === "GET" && path.startsWith("/v1/prices")) { const all = [{ id: "price_monthly", lookup_key: "vc_company_monthly", unit_amount: 19700, currency: "usd" }, { id: "price_setup", lookup_key: "vc_setup", unit_amount: 29700, currency: "usd" }, { id: "price_deep", lookup_key: "vc_deep_line", unit_amount: 7900, currency: "usd" }, { id: "price_deep3", lookup_key: "vc_deep_line_3", unit_amount: 19900, currency: "usd" }]; j = { data: all.filter((x) => decodeURIComponent(path).includes("lookup_keys[]=" + x.lookup_key)) }; }
  else if (method === "POST" && path === "/v1/invoices/create_preview") j = { amount_due: 4100, currency: "usd", livemode: false };
  else if (method === "POST" && path.startsWith("/v1/subscriptions/")) {
    const id = path.split("/").pop(), cur = S.subs[id];
    if (S.cardFails) j = { ...cur, pending_update: { expires_at: 1 }, latest_invoice: { id: "in_p", hosted_invoice_url: "https://invoice.stripe.com/i/test_unpaid" } };
    else { S.subs[id] = { ...cur, items: { data: cur.items.data.map((i) => (i.id === body["items[0][id]"] ? { ...i, quantity: Number(body["items[0][quantity]"]) } : i)) } }; j = S.subs[id]; }
  }
  else if (method === "POST" && path === "/v1/checkout/sessions") { const id = "cs_test_" + (++S.n); j = { id, url: "https://checkout.stripe.com/c/pay/" + id, expires_at: Math.floor(Date.now() / 1000) + 86400, livemode: false }; }
  else if (method === "POST" && path === "/v1/billing_portal/sessions") j = { id: "bps_test_" + (++S.n), url: "https://billing.stripe.com/p/session/test_" + S.n, livemode: false };
  else if (method === "GET" && path.startsWith("/v1/subscriptions/")) { const s = S.subs[path.split("/").pop()]; return s ? out(s) : out({ error: { message: "no such subscription" } }, 404); }
  else return out({ error: { message: "the stand-in does not know " + path } }, 404);
  if (key) S.idem[key] = j;
  return out(j);
};
const stripeCalls = (m, p) => S.calls.filter((c) => c.method === m && c.path.startsWith(p));

// ---- helpers
const db = async (path) => (await real(SUPA + "/rest/v1/" + path, { headers: { apikey: SECRET, authorization: "Bearer " + SECRET } })).json();
const route = (req, e = env) => billingRoute(req, e, new URL(req.url), cfg);
const begin = (who, tenant = T, extra = {}, e = env) => route(new Request(ORIGIN + "/api/billing/checkout", { method: "POST", headers: { origin: ORIGIN, "content-type": "application/json", ...(who ? { authorization: "Bearer " + TOK[who] } : {}), ...extra }, body: JSON.stringify({ tenant_id: tenant }) }), e);
const portal = (who, tenant = T) => route(new Request(ORIGIN + "/api/billing/portal", { method: "POST", headers: { origin: ORIGIN, "content-type": "application/json", authorization: "Bearer " + TOK[who] }, body: JSON.stringify({ tenant_id: tenant }) }));
const post = (path, who, body) => route(new Request(ORIGIN + path, { method: "POST", headers: { origin: ORIGIN, "content-type": "application/json", authorization: "Bearer " + TOK[who] }, body: JSON.stringify(body) }));
const get = (path, e = env) => route(new Request(ORIGIN + path), e);
const hook = (ev, { secret = WH, at = Math.floor(Date.now() / 1000), e = env, tamper = false } = {}) => {
  const raw = JSON.stringify(ev), sig = createHmac("sha256", secret).update(at + "." + raw).digest("hex");
  return route(new Request(ORIGIN + "/api/billing/webhook", { method: "POST", headers: { "stripe-signature": `t=${at},v1=${sig}`, "content-type": "application/json" }, body: tamper ? raw.replace("evt_", "evt_x") : raw }), e);
};
const RUN = randomUUID().slice(0, 8), evt = (n) => `evt_vctest_${RUN}_${n}`;
const sub = (id, over = {}) => ({ id, object: "subscription", livemode: false, status: "active", customer: null, cancel_at: null, cancel_at_period_end: false, metadata: {},
  items: { data: [{ id: "si_1", quantity: 1, current_period_end: Math.floor(Date.now() / 1000) + 30 * 86400, price: { id: "price_monthly", lookup_key: "vc_company_monthly" } }] }, ...over });
const record = async () => (await db("billing_subscription?select=*&tenant_id=eq." + T))[0];

console.log("who may start a checkout");
let r = await begin("admin", T, {}, { ...env, STRIPE_KEY: undefined });
check("with no Stripe key on the worker, billing is switched off", r.status === 503);
r = await begin("admin", T, {}, { ...env, STRIPE_KEY: "rk_live_would_be_a_live_key" });
check("a live key switches it off too: sandbox only", r.status === 503 && S.calls.length === 0);
r = await begin(null);
check("nobody signed in: refused", r.status === 401);
r = await begin("admin", T, { origin: "https://evil.example" });
check("a request from another site: refused", r.status === 403);
r = await begin("user");
check("a user who is not an admin cannot start their company's checkout", r.status === 403, await r.json());
r = await begin("agency");
check("an agency person cannot start the checkout of a company that pays for itself", r.status === 403);
r = await begin("admin", OTHER);
check("a company admin cannot open another payer's checkout", r.status === 403);
check("and none of those refusals reached Stripe or left a record", S.calls.length === 0 && !(await record()));

r = await portal("admin");
check("the portal cannot be opened before there is anything at Stripe", r.status === 409, r.status);
console.log("starting");
r = await begin("admin"); let j = await r.json();
check("the company's admin is given a ticket, not a Stripe address", r.status === 200 && /^\/billing\/go\/[0-9a-f-]{36}$/.test(j.go || ""), j);
const ticket = j.go;
r = await begin("admin"); j = await r.json();
check("asked twice, the same ticket", j.go === ticket, j);
const rec0 = await record();
check("our record exists before Stripe is called", rec0 && rec0.status === "none" && S.calls.length === 0, rec0);
r = await get(ticket);
const where = r.headers.get("location") || "";
check("the ticket answers with a redirect to Stripe's checkout", r.status === 303 && where.startsWith("https://checkout.stripe.com/"), [r.status, where]);
const cs = stripeCalls("POST", "/v1/checkout/sessions")[0] || { body: {} }, cu = stripeCalls("POST", "/v1/customers")[0] || { body: {} };
check("one customer and one checkout were made", stripeCalls("POST", "/v1/customers").length === 1 && stripeCalls("POST", "/v1/checkout/sessions").length === 1);
check("subscription mode, the monthly price once, and no set-up line while the switch is off", cs.body.mode === "subscription" && cs.body["line_items[0][price]"] === "price_monthly" && cs.body["line_items[0][quantity]"] === "1" && !cs.body["line_items[1][price]"], cs.body);
check("our record's id is on the session and on the subscription", cs.body["metadata[vc_subscription]"] === rec0.id && cs.body["subscription_data[metadata][vc_subscription]"] === rec0.id && cs.body.client_reference_id === rec0.id, cs.body);
check("the flexible billing mode is asked for", cs.body["subscription_data[billing_mode][type]"] === "flexible");
check("the billing address is collected, and a tax id where there is one", cs.body.billing_address_collection === "required" && cs.body["tax_id_collection[enabled]"] === "true");
check("each call carries a stable key and the pinned version", /^vc-checkout-/.test(cs.key || "") && /^vc-customer-/.test(cu.key || "") && !!cs.version);
check("nothing personal goes to Stripe: the customer is the company's name and our id", Object.keys(cu.body).sort().join() === "metadata[vc_payer],name" && !JSON.stringify(cu.body).includes("@"), cu.body);
const payer = (await db("billing_payer?select=*&id=eq." + rec0.payer_id))[0], op = (await db("billing_operation?select=*&id=eq." + ticket.split("/").pop()))[0];
check("the Stripe ids were saved as they arrived", /^cus_test_/.test(payer.stripe_customer_id || "") && op.state === "sent" && /^cs_test_/.test(op.stripe_session_id || ""), [payer, op]);
const before = S.calls.length;
r = await get(ticket);
check("the same request sent twice goes to the same checkout, and Stripe is not asked again", r.status === 303 && r.headers.get("location") === where && S.calls.length === before);
r = await get("/billing/go/" + randomUUID());
check("a ticket nobody was given leads nowhere", r.status === 410);
r = await get("/pay/" + LINK);
check("a link we sent opens that company's checkout", r.status === 303 && r.headers.get("location") === where, [r.status, r.headers.get("location")]);
r = await get("/pay/" + "0".repeat(48));
check("a made-up link does not", r.status === 404);

console.log("hearing from Stripe");
S.subs.sub_vctest1 = sub("sub_vctest1", { customer: payer.stripe_customer_id, metadata: { vc_subscription: rec0.id } });
const done = { id: evt(1), type: "checkout.session.completed", livemode: false, data: { object: { id: op.stripe_session_id, subscription: "sub_vctest1" } } };
r = await hook(done, { secret: "whsec_someone_else" });
check("a webhook with a bad signature is refused", r.status === 400 && (await record()).status === "none");
r = await hook(done, { tamper: true });
check("a body changed after signing is refused", r.status === 400);
r = await hook(done, { at: Math.floor(Date.now() / 1000) - 3600 });
check("a correctly signed but old webhook is refused", r.status === 400);
r = await hook({ ...done, livemode: true });
check("a live event is refused: sandbox only", r.status === 400 && (await record()).status === "none");
S.subs.sub_vctestearly = sub("sub_vctestearly", { customer: payer.stripe_customer_id, metadata: { vc_subscription: randomUUID() } });
r = await hook({ id: evt(2), type: "customer.subscription.created", livemode: false, data: { object: { id: "sub_vctestearly" } } });
check("a webhook that arrives before our record is saved is answered with an error, so Stripe sends it again", r.status === 500);
check("and is not marked as handled", (await db("billing_event?select=id&id=eq." + evt(2))).length === 0);
S.down = true; r = await hook(done); S.down = false;
check("if Stripe cannot be read back, nothing is applied and Stripe is asked to send it again", r.status === 500 && (await record()).status === "none");
r = await hook(done);
let rec = await record();
check("the confirmed checkout switches the subscription on", r.status === 200 && (await r.text()) === "applied" && rec.status === "active" && rec.stripe_subscription_id === "sub_vctest1" && rec.items.vc_company_monthly === 1 && !!rec.read_at && !!rec.current_period_end, rec);
const ent = (await db("entitlement?select=*&tenant_id=eq." + T))[0];
check("and the plan's limits are stored from what Stripe reported", ent.source === "subscription" && ent.lines === 12 && ent.product_pages === 150 && ent.questions_week === 75 && ent.markets === 1 && ent.deep_lines === 0, ent);
r = await hook(done);
const rec2 = await record();
check("the same webhook a second time does nothing", (await r.text()) === "duplicate" && rec2.updated_at === rec.updated_at);
S.subs.sub_vctest1 = { ...S.subs.sub_vctest1, status: "past_due" };
r = await hook({ id: evt(3), type: "invoice.payment_failed", livemode: false, data: { object: { id: "in_1", parent: { subscription_details: { subscription: "sub_vctest1" } } } } });
rec = await record();
check("a failed payment is recorded, with the day it first failed", (await r.text()) === "applied" && rec.status === "past_due" && !!rec.first_failed_at, rec);
r = await hook({ id: evt(4), type: "customer.subscription.updated", livemode: false, created: 1, data: { object: { id: "sub_vctest1", status: "active" } } });
rec = await record();
check("an older webhook after a newer one cannot put the old state back: Stripe is read, not the event", rec.status === "past_due", rec);
S.subs.sub_vctestother = sub("sub_vctestother", { customer: "cus_someone_else", metadata: { vc_subscription: rec0.id }, status: "canceled" });
r = await hook({ id: evt(5), type: "customer.subscription.deleted", livemode: false, data: { object: { id: "sub_vctestother" } } });
rec = await record();
const ev5 = (await db("billing_event?select=outcome&id=eq." + evt(5)))[0] || {};
check("a subscription that is not this payer's is refused and recorded, and changes nothing", (await r.text()) === "refused" && rec.status === "past_due" && rec.stripe_subscription_id === "sub_vctest1" && /^refused/.test(ev5.outcome || ""), [rec.status, ev5]);
S.subs.sub_vctest1 = { ...S.subs.sub_vctest1, status: "active", items: { data: [...S.subs.sub_vctest1.items.data, { id: "si_2", quantity: 1, current_period_end: Math.floor(Date.now() / 1000) + 30 * 86400, price: { id: "price_deep", lookup_key: "vc_deep_line" } }] } };
r = await hook({ id: evt(6), type: "invoice.paid", livemode: false, data: { object: { id: "in_2", subscription: "sub_vctest1" } } });
rec = await record(); const ent2 = (await db("entitlement?select=*&tenant_id=eq." + T))[0];
check("paid again: active, the failure cleared, and an add-on on the subscription raises the limits", rec.status === "active" && rec.first_failed_at === null && ent2.deep_lines === 1 && Number(ent2.cost_ceiling_usd) === 150, [rec, ent2]);

console.log("the portal");
r = await portal("user");
check("a user who is not an admin cannot open the portal", r.status === 403);
r = await portal("agency");
check("nor can an agency person, for a company that pays for itself", r.status === 403);
r = await portal("admin", OTHER);
check("nor can a company admin open another payer's portal", r.status === 403 && stripeCalls("POST", "/v1/billing_portal").length === 0);
r = await portal("admin"); j = await r.json();
check("the company's admin is given a ticket", r.status === 200 && /^\/billing\/portal\/[0-9a-f-]{36}$/.test(j.go || ""), j);
r = await get(j.go); const pc = stripeCalls("POST", "/v1/billing_portal/sessions")[0] || { body: {} };
check("which redirects to Stripe's portal, for this payer's own Stripe customer", r.status === 303 && (r.headers.get("location") || "").startsWith("https://billing.stripe.com/") && pc.body.customer === payer.stripe_customer_id && pc.body.return_url === ORIGIN + "/#/billing", [r.status, pc.body]);
r = await get(j.go);
check("the ticket works once", r.status === 410 && stripeCalls("POST", "/v1/billing_portal/sessions").length === 1);

console.log("adding to the plan");
const UP = { tenant_id: T, add: 1 };
r = await post("/api/billing/upgrade", "user", UP);
check("a user who is not an admin cannot ask what an add-on would cost", r.status === 403);
r = await post("/api/billing/upgrade", "admin", { ...UP, tenant_id: OTHER });
check("nor can a company admin for another payer", r.status === 403);
r = await post("/api/billing/upgrade", "admin", { ...UP, add: 50 });
check("more product lines than the company could use cannot be put in the cart", r.status === 409 && stripeCalls("POST", "/v1/invoices").length === 0, r.status);
r = await post("/api/billing/upgrade", "admin", UP); j = await r.json();
const pvw = stripeCalls("POST", "/v1/invoices/create_preview")[0] || { body: {} };
check("the payer is shown the monthly price and today's charge, both as Stripe gives them", r.status === 200 && j.monthly === 7900 && j.due_today === 4100 && j.currency === "usd" && !!j.op, j);
check("Stripe was asked to preview the existing item at one more, invoiced at once", pvw.body.subscription === "sub_vctest1" && pvw.body["subscription_details[items][0][id]"] === "si_2" && pvw.body["subscription_details[items][0][quantity]"] === "2" && pvw.body["subscription_details[proration_behavior]"] === "always_invoice" && !!pvw.body["subscription_details[proration_date]"], pvw.body);
check("a preview changes nothing", stripeCalls("POST", "/v1/subscriptions/").length === 0 && (await db("entitlement?select=deep_lines&tenant_id=eq." + T))[0].deep_lines === 1);
r = await post("/api/billing/upgrade/confirm", "agency", { op: j.op });
check("somebody else cannot confirm the payer's upgrade", r.status === 410 && stripeCalls("POST", "/v1/subscriptions/").length === 0);
const AGREED = (q) => ({ op: q.op, ack: true, due: q.due_today, monthly: q.monthly });
const asAdmin = async (fn, args) => (await real(SUPA + "/rest/v1/rpc/" + fn, { method: "POST", headers: { apikey: KEY, authorization: "Bearer " + TOK.admin, "content-type": "application/json" }, body: JSON.stringify(args) })).json();
r = await post("/api/billing/upgrade/confirm", "admin", { op: j.op });
check("a confirmation without the acknowledgement is refused and Stripe is not asked", r.status === 409 && stripeCalls("POST", "/v1/subscriptions/").length === 0);
r = await post("/api/billing/upgrade/confirm", "admin", { ...AGREED(j), due: 1 });
check("so is one that names an amount other than the one shown", r.status === 409 && stripeCalls("POST", "/v1/subscriptions/").length === 0);
S.cardFails = true; r = await post("/api/billing/upgrade/confirm", "admin", AGREED(j)); let k = await r.json(); S.cardFails = false;
let pk = await asAdmin("line_picker", { p_tenant: T });
check("the unpaid add-on stays in view on the picker, with Stripe's invoice link", pk.unpaid && pk.unpaid.pay_url === "https://invoice.stripe.com/i/test_unpaid", pk.unpaid);
const upd = stripeCalls("POST", "/v1/subscriptions/")[0] || { body: {} };
check("if the card fails the change is not applied, and the page is given Stripe's invoice page", r.status === 402 && k.unpaid && k.pay_url === "https://invoice.stripe.com/i/test_unpaid" && (await db("entitlement?select=deep_lines&tenant_id=eq." + T))[0].deep_lines === 1, k);
check("the change was sent so that Stripe holds it back unless paid, with its own stable key", upd.body.payment_behavior === "pending_if_incomplete" && upd.body.proration_behavior === "always_invoice" && upd.body["items[0][quantity]"] === "2" && /^vc-upgrade-/.test(upd.key || ""), upd.body);
r = await post("/api/billing/upgrade/confirm", "admin", { op: j.op });
check("that offer cannot be confirmed a second time", r.status === 410);
r = await post("/api/billing/upgrade", "admin", UP); j = await r.json();
r = await post("/api/billing/upgrade/confirm", "admin", AGREED(j)); k = await r.json();
check("paid: the plan now holds one more deep line", r.status === 200 && k.ok && k.applied && (await db("entitlement?select=deep_lines&tenant_id=eq." + T))[0].deep_lines === 2, k);
const n1 = stripeCalls("POST", "/v1/subscriptions/").length; r = await post("/api/billing/upgrade/confirm", "admin", { op: j.op });
check("the same confirmation sent twice does not charge twice", r.status === 410 && stripeCalls("POST", "/v1/subscriptions/").length === n1);

const kept = (await db("billing_operation?select=state,started_by,detail&id=eq." + j.op))[0];
check("the purchase is on record: who, when, what they were shown and that they agreed", kept.state === "done" && !!kept.started_by && kept.detail.shown_due === 4100 && kept.detail.shown_monthly === 7900 && kept.detail.acknowledged === true && !!kept.detail.confirmed_at, kept);
const ch = await asAdmin("billing_changes", { p_tenant: T }); pk = await asAdmin("line_picker", { p_tenant: T });
check("Billing lists it for the payer, with who confirmed it, and the unpaid notice has gone", ch.length === 2 && ch[0].paid === true && /@/.test(ch[0].by || "") && ch[1].paid === false && !pk.unpaid, [ch, pk.unpaid]);
r = await post("/api/billing/upgrade", "admin", UP); k = await r.json();
check("with every product line now covered, nothing more can be put in the cart", r.status === 409 && /Nothing was charged/.test(k.message || ""), k);

console.log("after it has finished");
r = await begin("admin");
check("a request to start, repeated after the subscription is active, is refused", r.status === 409, r.status);
const n0 = S.calls.length; r = await get(ticket);
check("and the old ticket leads back to Billing, not to a second checkout", r.status === 303 && r.headers.get("location") === ORIGIN + "/#/billing" && S.calls.length === n0);
r = await get("/pay/" + LINK);
check("so does the link we sent", r.status === 409 && S.calls.length === n0, r.status);
S.subs.sub_vctest1 = { ...S.subs.sub_vctest1, status: "canceled" };
r = await hook({ id: evt(7), type: "customer.subscription.deleted", livemode: false, data: { object: { id: "sub_vctest1" } } });
rec = await record(); const ent3 = (await db("entitlement?select=*&tenant_id=eq." + T))[0];
check("cancelled at Stripe: our copy says ended, and nothing the company holds is removed", rec.status === "canceled" && ent3.lines === 12, [rec.status, ent3.lines]);
r = await hook({ id: evt(8), type: "customer.created", livemode: false, data: { object: { id: "cus_x" } } });
check("an event we did not ask for is ignored", (await r.text()) === "ignored");
console.log(`ROUTES: ${pass} of ${pass + fail} passed`);
process.exit(fail ? 1 : 0);
