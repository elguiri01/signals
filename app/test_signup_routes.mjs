// The sign-up routes with the database stood in for: what the worker itself decides (origin, the bot field, the
// answer for each refusal, that a link opened by a mail scanner confirms nobody). node app/test_signup_routes.mjs
import { signupRoute } from "./signup.js";
const calls = []; let answer = { ok: true, person: "x" };
globalThis.fetch = async (u, o) => { calls.push({ fn: String(u).split("/rpc/")[1], body: JSON.parse(o.body) }); const fn = String(u).split("/rpc/")[1]; return new Response(JSON.stringify(fn === "signup_submit" ? answer : answer.flag), { status: 200 }); };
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
console.log(`SIGN-UP ROUTES: ${pass} of ${n} passed`); process.exit(pass === n ? 0 : 1);
