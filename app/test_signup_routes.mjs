// The sign-up routes with the database stood in for: what the worker itself decides (origin, the bot field, the
// answer for each refusal, that a link opened by a mail scanner confirms nobody). node app/test_signup_routes.mjs
import { signupRoute, signupPaid } from "./signup.js";
const calls = []; let answer = { ok: true, person: "x" };
const W = { site: true, stripe: [], mail: [], rpc: {}, mailOk: true };     // the world outside the worker, stood in for
globalThis.fetch = async (u, o = {}) => {
  u = String(u);
  if (u.includes("/rest/v1/rpc/")) {
    const fn = u.split("/rpc/")[1], body = JSON.parse(o.body); calls.push({ fn, body });
    if (W.rpc[fn]) return new Response(JSON.stringify(W.rpc[fn](body)), { status: 200 });
    return new Response(JSON.stringify(fn === "signup_submit" ? answer : answer.flag), { status: 200 });
  }
  if (u.includes("/auth/v1/")) { W.mail.push({ u, body: JSON.parse(o.body) }); return new Response("{}", { status: W.mailOk ? 200 : 422 }); }
  if (u.startsWith("https://api.stripe.com")) {
    const path = u.slice("https://api.stripe.com".length); W.stripe.push({ method: o.method, path, body: Object.fromEntries(new URLSearchParams(o.body || "")), idem: (o.headers || {})["idempotency-key"] });
    if (path.startsWith("/v1/customers")) return new Response(JSON.stringify({ id: "cus_T1", livemode: false }), { status: 200 });
    if (path.startsWith("/v1/prices")) return new Response(JSON.stringify({ data: [{ id: "price_m", lookup_key: "vc_company_monthly" }, { id: "price_s", lookup_key: "vc_setup" }] }), { status: 200 });
    if (path.startsWith("/v1/checkout/sessions")) return new Response(JSON.stringify({ id: "cs_test_1", url: "https://checkout.stripe.com/c/pay/cs_test_1", expires_at: Math.floor(Date.now() / 1000) + 86400, livemode: false }), { status: 200 });
    return new Response("{}", { status: 404 });
  }
  W.siteAsked = (W.siteAsked || 0) + 1;                                      // anything else is the company's own website being looked at
  if (!W.site) throw new Error("unreachable");
  return new Response("ok", { status: 200 });
};
const env = { SUPABASE_SECRET: "test-secret" }, cfg = { SUPA: "https://db.invalid", KEY: "k" };
const hit = (path, method = "GET", body, headers = {}) => { const req = new Request("https://app.verocontext.com" + path, { method, headers: { "content-type": "application/json", ...headers }, body: body ? JSON.stringify(body) : undefined }); return signupRoute(req, env, new URL(req.url), cfg); };
let pass = 0, n = 0; const check = (name, ok, d) => { n++; if (ok) pass++; console.log((ok ? "  ok    " : "  FAIL  ") + name + (ok || d === undefined ? "" : " | " + JSON.stringify(d).slice(0, 300))); };
const HOME = { origin: "https://verocontext.com", "cf-connecting-ip": "203.0.113.9" }, TOK = "a".repeat(64);

let r = await hit("/api/early-access", "POST", { email: "a@b.co", accept: true, wording: "ea-1" }, { origin: "https://elsewhere.example" });
check("a submission from any other site is refused and the database is not asked", r.status === 403 && calls.length === 0);
r = await hit("/api/early-access", "POST", { email: "a@b.co", accept: true, wording: "ea-1", company_site: "x" }, HOME);
check("the hidden field filled in: answered as if fine, and nothing recorded", r.status === 200 && calls.length === 0);
r = await hit("/api/early-access", "POST", { email: "a@b.co", accept: "yes", wording: "ea-1" }, HOME);
check("only a true tick counts as acceptance; the network is passed as a mark, not an address", calls[0].body.p.accept === false && /^[0-9a-f]{32}$/.test(calls[0].body.p.network) && !JSON.stringify(calls[0].body).includes("203.0.113.9"), calls[0]);
for (const [why, status] of [["accept_needed", 400], ["stale_form", 409], ["too_many", 429], ["terms_not_published", 503], ["closed", 503], ["email", 400]]) {
  answer = { ok: false, why }; r = await hit("/api/early-access", "POST", { email: "a@b.co", accept: true, wording: "ea-1" }, HOME); const j = await r.json();
  check("refused for " + why + ": " + status + " with a plain message", r.status === status && j.ok === false && j.message.length > 10, [r.status, j]);
}
answer = { ok: true, person: "p", new: false }; r = await hit("/api/early-access", "POST", { email: "a@b.co", accept: true, wording: "ea-1" }, HOME); let j = await r.json();
check("accepted: the answer says nothing about whether the address was known", r.status === 200 && JSON.stringify(j) === '{"ok":true}' && r.headers.get("access-control-allow-origin") === "https://verocontext.com", j);
r = await hit("/api/early-access", "OPTIONS", undefined, HOME);
check("the homepage's browser is allowed to ask", r.status === 204 && r.headers.get("access-control-allow-origin") === "https://verocontext.com");
calls.length = 0; r = await hit("/confirm/" + TOK);
check("opening the confirm link shows a button and confirms nothing", r.status === 200 && calls.length === 0 && (await r.text()).includes("Confirm my address"));
answer = { flag: true }; r = await hit("/confirm/" + TOK, "POST");
check("pressing it confirms", r.status === 200 && calls[0].fn === "signup_confirm" && (await r.text()).includes("confirmed"));
r = await hit("/confirm/not-a-token");
check("a link that is not ours is refused without asking the database", r.status === 404 && calls.length === 1);
calls.length = 0; r = await hit("/unsubscribe/" + TOK);
check("the unsubscribe link works in one click", r.status === 200 && calls[0].fn === "signup_unsubscribe" && (await r.text()).includes("unsubscribed"));
r = await hit("/unsubscribe/" + TOK, "POST");
check("and so does a mail program's own unsubscribe button", r.status === 200 && calls.length === 2);
answer = { flag: false }; r = await hit("/unsubscribe/" + "b".repeat(64));
check("an unknown unsubscribe link says so", r.status === 404);
check("any other address is left to the rest of the worker", (await hit("/api/else", "POST", {})) === null);

console.log("the sign-up page");
const APPO = { origin: "https://app.verocontext.com", "cf-connecting-ip": "203.0.113.9" }, OP = "11111111-2222-4333-8444-555555555555", PERSON = "99999999-2222-4333-8444-555555555555";
const FORM = { choice: "free", name: "Pat Example", company: "Example Fittings", website: "example-fittings.com", email: "pat@example-fittings.com", accept: true, news: false, wording: "su-1" };
const submits = () => calls.filter((c) => c.fn === "signup_submit");
calls.length = 0; W.siteAsked = 0; answer = { ok: false, why: "closed" };
r = await hit("/api/signup", "POST", FORM, APPO); j = await r.json();
check("with sign-up closed the route refuses, and the website is never looked at", r.status === 503 && /not open/.test(j.message) && W.siteAsked === 0 && submits().length === 1 && submits()[0].body.p.check_only === true, [r.status, j, W.siteAsked]);
calls.length = 0; r = await hit("/api/signup", "POST", { ...FORM, fax: "1" }, APPO);
check("the hidden field filled in: answered as if fine, nothing asked of anyone", r.status === 200 && calls.length === 0 && W.siteAsked === 0);
r = await hit("/api/signup", "POST", FORM, { origin: "https://elsewhere.example" });
check("a submission from any other site is refused", r.status === 403 && calls.length === 0);
answer = { ok: false, why: "domain", host: "example-fittings.com" }; r = await hit("/api/signup", "POST", { ...FORM, email: "pat@gmail.com" }, APPO); j = await r.json();
check("a free check with an email at another domain is told why and offered the paid choice", r.status === 400 && /own domain/.test(j.message) && /Subscribe/.test(j.message), j);
W.rpc.signup_submit = (b) => b.p.check_only ? { ok: true, checked: true, host: "example-fittings.com" } : b.p.site_answers ? { ok: true, person: PERSON, choice: b.p.choice } : { ok: false, why: "site_down" };
calls.length = 0; W.site = false; r = await hit("/api/signup", "POST", FORM, APPO); j = await r.json();
check("a website that does not answer is refused, and nobody is emailed", r.status === 400 && /could not reach/.test(j.message) && W.mail.length === 0 && submits()[1].body.p.site_answers === false, [j, W.mail.length]);
calls.length = 0; W.site = true; W.mail.length = 0; r = await hit("/api/signup", "POST", FORM, APPO); j = await r.json();
check("the free choice: recorded, a sign-in link sent to that address, and noted as sent", r.status === 200 && j.next === "email" && W.mail.length === 1 && W.mail[0].body.email === FORM.email && calls.some((c) => c.fn === "signup_link_sent") && !j.go, [j, W.mail]);
check("only true ticks are passed on: acceptance yes, product news no", submits()[1].body.p.accept === true && submits()[1].body.p.news === false);
calls.length = 0; W.mail.length = 0; r = await hit("/api/signup", "POST", { ...FORM, email: "pat@example-fittings.test", website: "example-fittings.test" }, APPO);
check("a test address is never handed to the mail service", r.status === 200 && W.mail.length === 0 && !calls.some((c) => c.fn === "signup_link_sent"));
calls.length = 0; r = await hit("/api/signup", "POST", { ...FORM, choice: "paid", email: "pat@agency.example.org" }, APPO); j = await r.json();
check("the paid choice with no Stripe key on the worker: refused before anything is recorded", r.status === 503 && submits().length === 1, [r.status, j]);
env.STRIPE_KEY = "sk_test_standin"; W.rpc.signup_checkout_begin = () => OP;
calls.length = 0; W.mail.length = 0; r = await hit("/api/signup", "POST", { ...FORM, choice: "paid", email: "pat@agency-elsewhere.com" }, APPO); j = await r.json();
check("the paid choice goes to a ticket of ours, not to an email, and Stripe has not been called yet", r.status === 200 && j.go === "/signup/pay/" + OP && W.mail.length === 0 && W.stripe.length === 0, j);
let saved = {}; W.rpc.signup_checkout_ticket = () => ({ op: OP, person: PERSON, email: "pat@agency-elsewhere.com", company: "Example Fittings", has_company: false, customer: saved.customer || null, session_url: saved.url || null, session_expires: saved.expires || null, setup_fee: false });
W.rpc.signup_checkout_save = (b) => { if (b.p_customer) saved.customer = b.p_customer; if (b.p_url) { saved.url = b.p_url; saved.expires = b.p_expires; } return null; };
r = await hit("/signup/pay/" + OP); const cs = W.stripe.find((x) => x.path === "/v1/checkout/sessions");
check("the ticket becomes a Checkout that names the sign-up record and no company", r.status === 303 && r.headers.get("location").startsWith("https://checkout.stripe.com/") && cs.body["metadata[vc_signup]"] === PERSON && cs.body["subscription_data[metadata][vc_signup]"] === PERSON && !("metadata[vc_subscription]" in cs.body) && cs.body.mode === "subscription" && cs.body["line_items[0][price]"] === "price_m" && !("line_items[1][price]" in cs.body), cs && cs.body);
check("every Stripe id is saved as it arrives, and each call carries a stable key", saved.customer === "cus_T1" && saved.url && W.stripe.filter((x) => x.method === "POST").every((x) => x.idem && x.idem.startsWith("vc-signup-")), [saved, W.stripe.map((x) => x.idem)]);
const before = W.stripe.length; r = await hit("/signup/pay/" + OP);
check("the same ticket again gives the same Checkout and Stripe is not called", r.status === 303 && r.headers.get("location") === saved.url && W.stripe.length === before);
saved = {}; W.rpc.signup_checkout_ticket = () => ({ op: OP, person: PERSON, email: "pat@example-fittings.com", company: "Example Fittings", has_company: false, free_check: true, customer: null, session_url: null, session_expires: null, setup_fee: false });
W.stripe.length = 0; r = await hit("/signup/pay/" + OP); const cs2 = W.stripe.find((x) => x.path === "/v1/checkout/sessions");
check("a free check subscribing pays through the same Checkout and comes back to the app, not to the sign-up page", r.status === 303 && cs2.body.success_url === "https://app.verocontext.com/?subscribed=1" && cs2.body["subscription_data[metadata][vc_signup]"] === PERSON && !("metadata[vc_subscription]" in cs2.body), cs2 && cs2.body);
W.rpc.signup_checkout_ticket = () => null; r = await hit("/signup/pay/" + OP);
check("an expired ticket says nothing was charged", r.status === 410 && /Nothing was charged/.test(await r.text()));
W.mail.length = 0; W.rpc.signup_paid = () => ({ result: "not paid yet" });
let out = await signupPaid(env, cfg, { id: "evt_1", type: "customer.subscription.created" }, { id: "sub_1", metadata: { vc_signup: PERSON } });
check("an event before the payment succeeds: nothing made, nobody emailed", out === "not paid yet" && W.mail.length === 0);
W.rpc.signup_paid = () => ({ result: "applied", made: true, tenant: "t1", email: "pat@agency-elsewhere.com", send_link: true }); calls.length = 0;
out = await signupPaid(env, cfg, { id: "evt_2", type: "invoice.paid" }, { id: "sub_1", metadata: { vc_signup: PERSON } });
check("the payment: the company is made by the database and the person is sent a sign-in link, once noted", out === "applied" && W.mail.length === 1 && calls.some((c) => c.fn === "signup_link_sent" && c.body.p_person === PERSON));
W.rpc.signup_paid = () => ({ result: "duplicate", made: false, tenant: "t1", email: "pat@agency-elsewhere.com", send_link: false }); W.mail.length = 0;
out = await signupPaid(env, cfg, { id: "evt_2", type: "invoice.paid" }, { id: "sub_1", metadata: { vc_signup: PERSON } });
check("the same event again: no second link", out === "duplicate" && W.mail.length === 0);
W.rpc.signup_state = () => ({ free_open: false, paid_open: false, pages: 50, rows: 3 }); r = await hit("/api/signup/state"); j = await r.json();
check("the page can ask what is open", r.status === 200 && j.free_open === false && j.pages === 50);

console.log(`SIGN-UP ROUTES: ${pass} of ${n} passed`); process.exit(pass === n ? 0 : 1);
