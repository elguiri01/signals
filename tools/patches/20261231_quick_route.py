#!/usr/bin/env python3
"""The worker's side of the three additions: the Turnstile check and the quick read on submit, the one-time
findings route, and the return link after an abandoned Checkout. Idempotent; aborts without writing on any
anchor that does not match exactly once; backs each file up first.   python3 tools/patches/20261231_quick_route.py"""
import pathlib, shutil, sys
APP = pathlib.Path(__file__).resolve().parents[2] / "app"
MARK = "quick_begin"
EDITS = {"signup.js": [
(  # the Turnstile check, ahead of everything
'''const corsFor = (req) =>''',
'''// Cloudflare Turnstile, checked here on the server. With no secret placed, nobody counts as checked: the sign-up is
// still taken and no quick read is started. A result is good for one use and only for our two sites.
async function human(req, env, token) {
  if (!env.TURNSTILE_SECRET || typeof token !== "string" || token.length < 10 || token.length > 2100) return false;
  try {
    const f = new URLSearchParams({ secret: env.TURNSTILE_SECRET, response: token }), ip = req.headers.get("cf-connecting-ip");
    if (ip) f.set("remoteip", ip);
    const r = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", { method: "POST", body: f, signal: AbortSignal.timeout(6000) }), d = await r.json();
    return r.ok && d.success === true && ["verocontext.com", "app.verocontext.com"].includes(d.hostname);
  } catch { return false; }
}

const corsFor = (req) =>'''),
(
'''  if (b.fax) return json({ ok: true }, 200, h);                              // a field people never see: only a bot fills it in
  const cut = (v, n) => String(v || "").slice(0, n);
  const p = { form: "signup",''',
'''  if (b.fax) return json({ ok: true }, 200, h);                              // a field people never see: only a bot fills it in
  const pressed = new Date().toISOString(), checked = await human(req, env, b.human);
  if (env.TURNSTILE_SECRET && !checked) return json({ ok: false, why: "not_checked", message: "Please complete the check above the button, then press it again." }, 400, h);   // nothing has been read or recorded
  const cut = (v, n) => String(v || "").slice(0, n);
  const p = { form: "signup",'''),
(
'''  const emailed = await signInLink(env, cfg, p.email.trim().toLowerCase());
  if (emailed) await svc(env, cfg, "signup_link_sent", { p_person: r.data.person });
  return json({ ok: true, next: "email" }, 200, h);''',
'''  // The quick read starts here, on the press of the button, not at the worker's next look. Every limit is the
  // database's. A refusal never refuses the sign-up: the link is sent either way and the results follow by email.
  const q = await svc(env, cfg, "quick_begin", { p_person: r.data.person, p_network: p.network, p_pressed: pressed, p_human: checked });
  const emailed = await signInLink(env, cfg, p.email.trim().toLowerCase());
  if (emailed) await svc(env, cfg, "signup_link_sent", { p_person: r.data.person });
  const started = q.ok && q.data && q.data.ok === true;
  return json({ ok: true, next: "email", quick: started && q.data.show ? { id: q.data.id, key: q.data.key } : null, later: !started }, 200, h);'''),
(
'''export async function signupRoute(req, env, url, cfg) {
  const p = url.pathname, m = req.method;''',
'''// The one-time page's question: the few public findings of one quick read, asked for with its id and key in the
// body, never in the address. Anything else gets the same empty answer.
async function quickView(req, env, cfg) {
  const o = req.headers.get("origin") || "";
  if (o !== HOME && o !== APP) return json({}, 403);
  let b;
  try { b = await req.json(); } catch { return json({}, 400, corsFor(req)); }
  if (!/^[0-9a-f-]{36}$/.test(String(b.id || "")) || !/^[0-9a-f]{64}$/.test(String(b.key || ""))) return json({}, 200, corsFor(req));
  const r = await svc(env, cfg, "quick_view", { p_id: b.id, p_key: b.key });
  return json(r.ok && r.data ? r.data : {}, 200, corsFor(req));
}

// The return link after an abandoned Checkout. Opening it shows a button and uses nothing up, because programs that
// scan email open links too. Pressing the button uses the link, once.
const signIn = `<p>Please <a href="${APP}/">sign in by email at app.verocontext.com</a>. We will send you a new link.</p>`;
const button = (label, action) => `<form method="post"${action ? ` action="${action}"` : ""} style="margin:.6em 0"><button style="font:inherit;padding:.7em 1.2em;background:#102941;color:#FAF7F0;border:0;border-radius:2px;cursor:pointer">${label}</button></form>`;
async function comeBack(req, env, cfg, token, free) {
  if (!/^[0-9a-f]{64}$/.test(token)) return page("That link is not right", signIn, 404);
  const to = (u) => new Response(null, { status: 303, headers: { location: u, "cache-control": "no-store", "referrer-policy": "no-referrer" } });
  if (free) {
    const f = await svc(env, cfg, "return_choose_free", { p_token: token });
    if (!f.ok || !f.data || !f.data.ok) return page("This link has been used or has expired", signIn, 410);
    await svc(env, cfg, "quick_begin", { p_person: f.data.person, p_network: await network(req, env), p_pressed: new Date().toISOString(), p_human: false });   // not checked here, so nothing is read yet
    if (await signInLink(env, cfg, f.data.email)) await svc(env, cfg, "signup_link_sent", { p_person: f.data.person });
    return page("Check your email", "<p>We have sent you a sign-in link. Open it to start your free check. Nothing was charged.</p>");
  }
  if (req.method === "GET") return page("Pick up where you left off", "<p>Nothing was charged when you left. Press the button to carry on.</p>" + button("Carry on"));
  const r = await svc(env, cfg, "return_open", { p_token: token });
  if (!r.ok || !r.data) return page("That did not go through", "<p>Please try the link again in a moment.</p>", 502);
  const d = r.data;
  if (!d.ok) return page(d.why === "bad" ? "That link is not right" : "This link has been used or has expired", signIn, d.why === "bad" ? 404 : 410);
  if (d.kind === "has_account") return to(APP + "/");
  if (d.kind === "free") {                                                   // signed in, on their own finished results. Nothing is run again
    try {
      const g = await fetch(cfg.SUPA + "/auth/v1/admin/generate_link", { method: "POST", headers: { apikey: env.SUPABASE_SECRET, authorization: "Bearer " + env.SUPABASE_SECRET, "content-type": "application/json" }, body: JSON.stringify({ type: "magiclink", email: d.email, redirect_to: APP + "/" }) });
      const j = await g.json();
      if (g.ok && typeof j.action_link === "string" && j.action_link.startsWith(cfg.SUPA + "/")) return to(j.action_link);
    } catch { /* fall through */ }
    return page("Sign in to see your results", signIn);
  }
  if (!d.offer_free) return to(APP + "/signup/pay/" + d.op);                 // a fresh Checkout on the same sign-up record
  return page("Pick up where you left off", `<p>Your details are kept. Nothing was charged when you left.</p><p><a href="${APP}/signup/pay/${d.op}" style="display:inline-block;padding:.7em 1.2em;background:#102941;color:#FAF7F0;border-radius:2px;text-decoration:none">Continue to payment</a></p><p style="margin-top:1.6em">Or start with the free check of your website. It is one-off and needs no card.</p>` + button("Run the free check", "/return/" + token + "/free"));
}

export async function signupRoute(req, env, url, cfg) {
  const p = url.pathname, m = req.method;'''),
(
'''  let t = /^\\/signup\\/pay\\/([^/]+)$/.exec(p);''',
'''  if (p === "/api/signup/quick") return m === "OPTIONS" ? new Response(null, { status: 204, headers: corsFor(req) }) : m === "POST" ? quickView(req, env, cfg) : null;
  let t = /^\\/return\\/([^/]+)(\\/free)?$/.exec(p);
  if (t && (m === "POST" || (m === "GET" && !t[2]))) return comeBack(req, env, cfg, t[1], !!t[2]);
  t = /^\\/signup\\/pay\\/([^/]+)$/.exec(p);'''),
], "worker.js": [
(
'''script-src 'self'; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self' https:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" });''',
'''script-src 'self' https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; style-src 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self' https:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" });'''),
], "deploy.py": [
(
'''    files = {"metadata": ("metadata.json", json.dumps(meta), "application/json"),''',
'''    try:                                        # the Turnstile secret, if Adrian has placed it: {"turnstile": {"secret": "..."}}. Handed to the worker, never printed
        with open(db.KEYS) as f:
            ts = (json.load(f).get("turnstile") or {}).get("secret")
    except Exception:
        ts = None
    if ts and isinstance(ts, str) and not ts.startswith(("1x0000", "2x0000", "3x0000")):      # Cloudflare's published dummy secrets pass everybody: never deployed
        meta["bindings"].append({"type": "secret_text", "name": "TURNSTILE_SECRET", "text": ts})
    print("turnstile:", "secret handed to the worker" if any(b["name"] == "TURNSTILE_SECRET" for b in meta["bindings"]) else "not set: no quick read can start from the form")
    files = {"metadata": ("metadata.json", json.dumps(meta), "application/json"),'''),
]}
MARKS = {"signup.js": "quick_begin", "worker.js": "frame-src https://challenges.cloudflare.com", "deploy.py": "TURNSTILE_SECRET"}
out = {}
for name, edits in EDITS.items():
    s = (APP / name).read_text()
    if MARKS[name] in s:
        print("already applied:", name); continue
    for old, new in edits:
        if s.count(old) != 1:
            sys.exit("ABORT, nothing written: an anchor in %s matched %d times: %s" % (name, s.count(old), old[:70]))
        s = s.replace(old, new)
    out[name] = s
for name, s in out.items():
    shutil.copy(APP / name, "/tmp/claude-1000/-home-adrian/51eb17a1-8706-44ef-8d24-e5eb68dde12b/scratchpad/%s.before-quick" % name)
    (APP / name).write_text(s); print("patched:", name)
