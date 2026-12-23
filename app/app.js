// Sign-in for VeroContext. No library: the browser talks to Supabase Auth and the database's own access rules.
// The key below is the publishable one, made to sit in a page; what a person can read is decided in the database.
(function () {
  var SUPA = "__SUPABASE_URL__", KEY = "__SUPABASE_KEY__", STORE = "vc.session";
  var $ = function (id) { return document.getElementById(id); };
  var views = ["v-loading", "v-signin", "v-sent", "v-home"];
  function show(id) { views.forEach(function (v) { $(v).hidden = v !== id; }); $("signout").hidden = id !== "v-home"; }
  function load() { try { return JSON.parse(localStorage.getItem(STORE)); } catch (e) { return null; } }
  function save(s) { if (s) localStorage.setItem(STORE, JSON.stringify(s)); else localStorage.removeItem(STORE); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

  function call(path, opts, token) {
    opts = opts || {};
    var h = { apikey: KEY, "content-type": "application/json" };
    if (token) h.authorization = "Bearer " + token;
    return fetch(SUPA + path, { method: opts.method || "GET", headers: h, body: opts.body ? JSON.stringify(opts.body) : undefined })
      .then(function (r) { return r.text().then(function (t) { var d = null; try { d = t ? JSON.parse(t) : null; } catch (e) {} return { ok: r.ok, status: r.status, data: d }; }); });
  }

  function fromHash() {
    if (!location.hash || location.hash.length < 2) return null;
    var p = new URLSearchParams(location.hash.slice(1)), out = null;
    if (p.get("access_token")) out = { access_token: p.get("access_token"), refresh_token: p.get("refresh_token"), expires_at: Math.floor(Date.now() / 1000) + Number(p.get("expires_in") || 3600) };
    else if (p.get("error") || p.get("error_code")) out = { error: true };
    history.replaceState(null, "", location.pathname);          // the token never stays in the address bar or history
    return out;
  }

  function fresh(s) {
    if (!s) return Promise.resolve(null);
    if (s.expires_at - 90 > Date.now() / 1000) return Promise.resolve(s);
    if (!s.refresh_token) return Promise.resolve(null);
    return call("/auth/v1/token?grant_type=refresh_token", { method: "POST", body: { refresh_token: s.refresh_token } }).then(function (r) {
      if (!r.ok || !r.data || !r.data.access_token) return null;
      var n = { access_token: r.data.access_token, refresh_token: r.data.refresh_token, expires_at: Math.floor(Date.now() / 1000) + (r.data.expires_in || 3600) };
      save(n); return n;
    });
  }

  function signin(message, bad) {
    show("v-signin");
    if (message) { $("note").textContent = message; $("note").className = "note" + (bad ? " bad" : ""); }
    $("email").focus();
  }

  function home(s) {
    var t = s.access_token;
    return call("/auth/v1/user", null, t).then(function (u) {
      if (!u.ok || !u.data || !u.data.id) { save(null); return signin("Please sign in again.", false); }
      var uid = u.data.id, email = u.data.email || "";
      return call("/rest/v1/rpc/accept_invites", { method: "POST", body: {} }, t).then(function () {
        return Promise.all([
          call("/rest/v1/agency?select=id,name", null, t),
          call("/rest/v1/agency_member?select=agency_id,is_admin,display_name&user_id=eq." + uid, null, t),
          call("/rest/v1/tenant?select=id,name,agency_id&order=name", null, t),
          call("/rest/v1/member?select=tenant_id,display_name,is_admin,can_answer,can_verify,can_engage,can_approve&user_id=eq." + uid, null, t)
        ]);
      }).then(function (r) {
        var agencies = r[0].data || [], am = r[1].data || [], companies = r[2].data || [], mem = r[3].data || [];
        var name = ((am[0] && am[0].display_name) || (mem[0] && mem[0].display_name) || "").trim();
        $("hello-name").textContent = name ? ", " + name + "." : ".";
        $("who").textContent = "Signed in as " + email + ".";
        var box = $("panels"); box.textContent = "";
        am.forEach(function (m) {
          var a = agencies.filter(function (x) { return x.id === m.agency_id; })[0]; if (!a) return;
          var p = el("div", "panel"); p.appendChild(el("h2", null, a.name));
          var mine = companies.filter(function (c) { return c.agency_id === a.id; });
          p.appendChild(el("p", null, mine.length ? "Your agency looks after " + mine.map(function (c) { return c.name; }).join(", ") + "." : "Your agency looks after no companies yet."));
          p.appendChild(el("span", "tag", m.is_admin ? "Agency admin" : "Agency")); box.appendChild(p);
        });
        mem.forEach(function (m) {
          var c = companies.filter(function (x) { return x.id === m.tenant_id; })[0]; if (!c) return;
          var p = el("div", "panel"); p.appendChild(el("h2", null, c.name));
          var can = m.is_admin ? ["Admin"] : [["can_answer", "Answer questions"], ["can_verify", "Verify facts"], ["can_engage", "Forum threads"], ["can_approve", "Approve content"]].filter(function (k) { return m[k[0]]; }).map(function (k) { return k[1]; });
          p.appendChild(el("p", null, can.length ? "This is what you can do here." : "You can read here. Ask your admin if you need to do more."));
          can.forEach(function (x) { p.appendChild(el("span", "tag" + (m.is_admin ? "" : " quiet"), x)); }); box.appendChild(p);
        });
        if (!am.length && !mem.length) {
          var p = el("div", "panel"); p.appendChild(el("h2", null, "No access yet"));
          p.appendChild(el("p", null, "This address is not attached to a company. Ask your admin to invite " + email + ", then sign in again.")); box.appendChild(p);
        } else {
          var q = el("div", "panel"); q.appendChild(el("h2", null, "More is on its way")); q.appendChild(el("p", null, "Your questions, knowledge base and forum threads will appear here.")); box.appendChild(q);
        }
        show("v-home");
      });
    });
  }

  $("form").addEventListener("submit", function (e) {
    e.preventDefault();
    var mail = $("email").value.trim().toLowerCase(), btn = this.querySelector("button");
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(mail)) return signin("That does not look like an email address.", true);
    btn.disabled = true; $("note").className = "note"; $("note").textContent = "Sending…";
    call("/auth/v1/otp?redirect_to=" + encodeURIComponent(location.origin + "/"), { method: "POST", body: { email: mail, create_user: false } }).then(function (r) {
      btn.disabled = false;
      // An address with no account gets the same message as one with: the page does not say who is a customer.
      if (r.ok || (r.status >= 400 && r.status < 500 && r.status !== 429)) { $("sent-to").textContent = mail; return show("v-sent"); }
      signin(r.status === 429 ? "Too many requests just now. Please wait a minute and try again." : "We could not send the link. Please try again shortly.", true);
    }).catch(function () { btn.disabled = false; signin("We could not reach the service. Check your connection and try again.", true); });
  });
  $("again").addEventListener("click", function () { signin("The link works once and lasts an hour.", false); });
  $("signout").addEventListener("click", function () {
    var s = load(); save(null);
    (s ? call("/auth/v1/logout", { method: "POST", body: {} }, s.access_token) : Promise.resolve()).catch(function () {}).then(function () { $("email").value = ""; signin("You are signed out.", false); });
  });

  var h = fromHash();
  if (h && h.error) { save(null); signin("That link has expired or has already been used. Enter your email for a new one.", true); }
  else {
    if (h) save(h);
    fresh(load()).then(function (s) { if (s) return home(s); save(null); signin(); }).catch(function () { signin("We could not reach the service. Please try again.", true); });
  }
})();
