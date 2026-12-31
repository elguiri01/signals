// The worker's part of the quick read and the return link, with the database, Turnstile, Stripe and the mail stood in for.
import { signupRoute } from "./signup.js";
const W = { rpc: {}, calls: [], verify: [], site: 0, mail: [], links: 0, turnstile: { success: true, hostname: "app.verocontext.com" } };
globalThis.fetch = async (u, o = {}) => {
  u = String(u);
  if (u.includes("/rest/v1/rpc/")) { const fn = u.split("/rpc/")[1], body = JSON.parse(o.body); W.calls.push({ fn, body }); return new Response(JSON.stringify(W.rpc[fn] ? W.rpc[fn](body) : null), { status: 200 }); }
  if (u.includes("turnstile/v0/siteverify")) { W.verify.push(Object.fromEntries(o.body)); return new Response(JSON.stringify(W.turnstile), { status: 200 }); }
  if (u.includes("/auth/v1/admin/generate_link")) { W.links++; return new Response(JSON.stringify({ properties: { action_link: "https://db.invalid/auth/v1/verify?token=t&type=magiclink" } }), { status: 200 }); }
  if (u.includes("/auth/v1/")) { W.mail.push(JSON.parse(o.body)); return new Response("{}", { status: 200 }); }
  W.site++; return new Response("ok", { status: 200 });
};
const cfg = { SUPA: "https://db.invalid", KEY: "k" }, ON = { SUPABASE_SECRET: "s", TURNSTILE_SECRET: "ts" }, OFF = { SUPABASE_SECRET: "s" };
const hit = (env, path, method = "GET", body, headers = { origin: "https://app.verocontext.com", "cf-connecting-ip": "203.0.113.9" }) => signupRoute(new Request("https://app.verocontext.com" + path, { method, headers: { "content-type": "application/json", ...headers }, body: body ? JSON.stringify(body) : undefined }), env, new URL("https://app.verocontext.com" + path), cfg);
let pass = 0, n = 0; const check = (name, ok, d) => { n++; if (ok) pass++; console.log((ok ? "  ok    " : "  FAIL  ") + name + (ok || d === undefined ? "" : " | " + JSON.stringify(d).slice(0, 300))); };
const reset = () => { W.calls.length = 0; W.verify.length = 0; W.site = 0; W.mail.length = 0; W.links = 0; };
const form = { choice: "free", name: "Ann Test", company: "Dryers One", website: "dryers-one.example.org", email: "ann@dryers-one.example.org", accept: true, wording: "su-1" };
W.rpc.signup_submit = (b) => b.p.check_only ? { ok: true, checked: true, host: "dryers-one.example.org" } : { ok: true, person: "p1" };
W.rpc.quick_begin = () => ({ ok: true, id: "11111111-1111-1111-1111-111111111111", key: "k".repeat(0) + "a".repeat(64), show: true });
W.rpc.signup_link_sent = () => true;

let r = await hit(ON, "/api/signup", "POST", form), j = await r.json();
check("no Turnstile result: refused with a plain message", r.status === 400 && j.why === "not_checked" && j.message.length > 10, [r.status, j]);
check("and nothing was read, recorded or spent: the database, the website and the mail service were not asked", W.calls.length === 0 && W.site === 0 && W.mail.length === 0, W.calls);
reset(); W.turnstile = { success: false }; r = await hit(ON, "/api/signup", "POST", { ...form, human: "x".repeat(40) });
check("a Turnstile result that Cloudflare does not confirm: the same refusal, nothing read", r.status === 400 && W.verify.length === 1 && W.calls.length === 0 && W.site === 0);
reset(); W.turnstile = { success: true, hostname: "evil.example" }; r = await hit(ON, "/api/signup", "POST", { ...form, human: "x".repeat(40) });
check("a result made for some other website is not accepted", r.status === 400 && W.calls.length === 0);
reset(); W.turnstile = { success: true, hostname: "app.verocontext.com" }; r = await hit(ON, "/api/signup", "POST", { ...form, human: "x".repeat(40) }); j = await r.json();
const qb = W.calls.find((c) => c.fn === "quick_begin");
check("a confirmed result: the secret and the visitor address go to Cloudflare, and the check runs before anything else", W.verify[0].secret === "ts" && W.verify[0].remoteip === "203.0.113.9" && W.calls[0].fn === "signup_submit");
check("the quick read is started from the route itself, on the press of the button, marked as checked", qb && qb.body.p_human === true && qb.body.p_person === "p1" && /^[0-9a-f]{32}$/.test(qb.body.p_network) && Math.abs(Date.now() - Date.parse(qb.body.p_pressed)) < 5000, qb);
check("it is started before the sign-in email is asked for, not after", W.calls.findIndex((c) => c.fn === "quick_begin") < W.calls.findIndex((c) => c.fn === "signup_link_sent"));
check("the page is given the one read's id and key, and the link is sent", j.ok && j.next === "email" && j.quick && j.quick.key.length === 64 && j.later === false && W.mail.length === 1, j);
for (const why of ["day", "network", "already_read"]) {
  reset(); W.rpc.quick_begin = () => ({ ok: false, why }); r = await hit(ON, "/api/signup", "POST", { ...form, human: "x".repeat(40) }); j = await r.json();
  check("a quick read refused for " + why + ": the sign-up is still taken, the link is still sent, and the person is told results follow by email", r.status === 200 && j.ok && j.quick === null && j.later === true && W.mail.length === 1, j);
}
reset(); W.rpc.quick_begin = () => ({ ok: true, id: "11111111-1111-1111-1111-111111111111", key: "a".repeat(64), show: false }); r = await hit(ON, "/api/signup", "POST", { ...form, human: "x".repeat(40) }); j = await r.json();
check("with the at-once display off the page is given nothing to show", j.ok && j.quick === null && j.later === false, j);
reset(); W.rpc.quick_begin = (b) => b.p_human ? { ok: true, id: "1", key: "a", show: true } : { ok: false, why: "not_checked" }; r = await hit(OFF, "/api/signup", "POST", { ...form, human: "x".repeat(40) }); j = await r.json();
check("with no Turnstile secret placed nobody counts as checked: the sign-up is taken and no quick read starts", j.ok && j.quick === null && W.verify.length === 0 && W.calls.find((c) => c.fn === "quick_begin").body.p_human === false, j);
reset(); r = await hit(ON, "/api/signup", "POST", { ...form, human: "x".repeat(40), fax: "bot" });
check("the hidden field still stops a bot before anything, Turnstile included", r.status === 200 && W.calls.length === 0 && W.verify.length === 0);

// the one-time page's question
W.rpc.quick_view = (b) => b.p_key === "a".repeat(64) ? { state: "done", facts: [] } : null;
reset(); r = await hit(ON, "/api/signup/quick", "POST", { id: "11111111-1111-1111-1111-111111111111", key: "a".repeat(64) }, { origin: "https://elsewhere.example" });
check("the findings are not answered to another website's page", r.status === 403 && W.calls.length === 0);
reset(); r = await hit(ON, "/api/signup/quick", "POST", { id: "1 or 1=1", key: "a".repeat(64) }); j = await r.json();
check("a malformed id or key gets an empty answer and the database is not asked", r.status === 200 && Object.keys(j).length === 0 && W.calls.length === 0);
reset(); r = await hit(ON, "/api/signup/quick", "POST", { id: "11111111-1111-1111-1111-111111111111", key: "b".repeat(64) }); j = await r.json();
check("a wrong key gets the same empty answer", Object.keys(j).length === 0 && W.calls.length === 1);
r = await hit(ON, "/api/signup/quick", "POST", { id: "11111111-1111-1111-1111-111111111111", key: "a".repeat(64) }); j = await r.json();
check("the right id and key get the findings, never cached", j.state === "done" && r.headers.get("cache-control") === "no-store");

// the return link
const T = "c".repeat(64);
reset(); r = await hit(ON, "/return/" + T, "GET"); let body = await r.text();
check("opening the link shows a button and uses nothing up: a program that scans email cannot spend it", r.status === 200 && body.includes("<form method=\"post\"") && W.calls.length === 0);
W.rpc.return_open = () => ({ ok: true, kind: "paid", op: "22222222-2222-2222-2222-222222222222", offer_free: false });
r = await hit(ON, "/return/" + T, "POST");
check("pressing it, for a person with no company: straight to a fresh Checkout on their sign-up record", r.status === 303 && r.headers.get("location") === "https://app.verocontext.com/signup/pay/22222222-2222-2222-2222-222222222222");
W.rpc.return_open = () => ({ ok: true, kind: "paid", op: "22222222-2222-2222-2222-222222222222", offer_free: true }); r = await hit(ON, "/return/" + T, "POST"); body = await r.text();
check("if their email matches the website the page also offers the free check", r.status === 200 && body.includes("/signup/pay/22222222-2222-2222-2222-222222222222") && body.includes("/return/" + T + "/free"));
reset(); W.rpc.return_open = () => ({ ok: true, kind: "free", email: "hal@return-h.example.org" }); r = await hit(ON, "/return/" + T, "POST");
check("for a person with a finished free check: signed in and sent to their results, and nothing else is asked for", r.status === 303 && r.headers.get("location").startsWith("https://db.invalid/auth/v1/verify") && W.links === 1 && W.calls.length === 1 && W.site === 0);
for (const why of ["used", "expired"]) { W.rpc.return_open = () => ({ ok: false, why }); r = await hit(ON, "/return/" + T, "POST"); body = await r.text();
  check("a link that is " + why + " asks them to sign in by email and shows nothing else", r.status === 410 && body.includes("sign in by email") && !body.includes("@")); }
W.rpc.return_open = () => ({ ok: true, kind: "has_account" }); r = await hit(ON, "/return/" + T, "POST");
check("someone who has subscribed since is sent to the app", r.status === 303 && r.headers.get("location") === "https://app.verocontext.com/");
reset(); r = await hit(ON, "/return/not-a-token", "POST");
check("a malformed link is refused without asking the database", r.status === 404 && W.calls.length === 0);
reset(); W.rpc.return_choose_free = () => ({ ok: true, email: "amy@return-a.example.org", person: "p9" }); W.rpc.quick_begin = () => ({ ok: false, why: "not_checked" }); r = await hit(ON, "/return/" + T + "/free", "POST"); body = await r.text();
check("choosing the free check there sends a sign-in link, and reads nothing before it is opened", r.status === 200 && W.mail.length === 1 && W.calls.find((c) => c.fn === "quick_begin").body.p_human === false && W.site === 0);
W.rpc.return_choose_free = () => ({ ok: false }); r = await hit(ON, "/return/" + T + "/free", "POST");
check("and only from the page the link opened", r.status === 410);

console.log(`QUICK ROUTES: ${pass} of ${n} passed`);
process.exit(pass === n ? 0 : 1);
