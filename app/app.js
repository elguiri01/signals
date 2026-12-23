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
    if (opts.prefer) h.prefer = opts.prefer;
    if (token) h.authorization = "Bearer " + token;
    return fetch((opts.own ? "" : SUPA) + path, { method: opts.method || "GET", headers: h, body: opts.body ? JSON.stringify(opts.body) : undefined })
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
          companies.forEach(function (c) {
            var agencyHere = am.some(function (m) { return m.agency_id === c.agency_id; });
            var adminHere = mem.some(function (m) { return m.tenant_id === c.id && m.is_admin; });
            if (agencyHere || adminHere) people(c, uid, box);
          });
          $("v-home").classList.add("wide");
          var q = el("div", "panel"); q.appendChild(el("h2", null, "More is on its way")); q.appendChild(el("p", null, "Your questions, knowledge base and forum threads will appear here.")); box.appendChild(q);
        }
        show("v-home");
      });
    });
  }

  // ---- Users: who is at a company, what each may do, and invitations. The database decides who may change what.
  // Two levels are shown: Admin and User. A new user starts with DEFAULTS; the four permissions sit behind a
  // "Permissions" link for an admin or the agency to adjust later.
  var PERMS = [["can_answer", "Answer questions"], ["can_verify", "Verify facts"], ["can_engage", "Work on forum threads"], ["can_approve", "Approve content"]];
  var DEFAULTS = { can_answer: true, can_verify: false, can_engage: true, can_approve: false };
  function authed(fn) { return fresh(load()).then(function (s) { if (!s) { save(null); signin("Please sign in again.", false); throw new Error("signed out"); } return fn(s.access_token); }); }
  function roleChooser(isAdmin, name, onChange) {
    var w = el("div", "roles");
    [["user", "User"], ["admin", "Admin"]].forEach(function (k) {
      var l = el("label"), i = document.createElement("input"); i.type = "radio"; i.name = name; i.value = k[0]; i.id = name + k[0]; i.checked = (k[0] === "admin") === !!isAdmin;
      l.appendChild(i); l.appendChild(document.createTextNode(k[1])); w.appendChild(l);
      i.addEventListener("change", function () { if (i.checked && onChange) onChange(k[0] === "admin", function () { w.set(k[0] !== "admin"); }); });
    });
    w.isAdmin = function () { return w.querySelector("input[value=admin]").checked; };
    w.set = function (a) { w.querySelector("input[value=" + (a ? "admin" : "user") + "]").checked = true; };
    return w;
  }
  function people(c, uid, box) {
    var p = el("div", "panel"), list = el("div", "people"), msg = el("p", "note");
    p.appendChild(el("h2", null, c.name + ": people")); p.appendChild(el("p", null, "Who is at this company. An admin can do everything and manage this list."));
    p.appendChild(list); p.appendChild(msg);
    function say(t, bad) { t = t || ""; if (t) { t = t.charAt(0).toUpperCase() + t.slice(1); if (!/[.!?]$/.test(t)) t += "."; } msg.textContent = t; msg.className = "note" + (bad ? " bad" : ""); }
    function twoClick(label, sure, act) {
      var b = el("button", "linkish", label), armed = false; b.type = "button";
      b.addEventListener("click", function () { if (!armed) { armed = true; b.textContent = sure; setTimeout(function () { armed = false; b.textContent = label; }, 4000); return; } act(); });
      return b;
    }
    function refresh() {
      return authed(function (t) {
        return Promise.all([
          call("/rest/v1/member?select=user_id,display_name,email,is_admin,can_answer,can_verify,can_engage,can_approve&tenant_id=eq." + c.id + "&order=added_at", null, t),
          call("/rest/v1/invite?select=id,email,display_name,is_admin,can_answer,can_verify,can_engage,can_approve&tenant_id=eq." + c.id + "&accepted_at=is.null&order=created_at", null, t)
        ]);
      }).then(function (r) {
        var ms = r[0].data || [], inv = r[1].data || []; list.textContent = "";
        if (!ms.length && !inv.length) list.appendChild(el("div", "empty", "Nobody yet. Invite the first person below; make them an admin so they can invite the rest."));
        ms.forEach(function (m) {
          var row = el("div", "person"), who = el("div"); who.appendChild(el("b", null, m.display_name || m.email || "Unnamed")); who.appendChild(el("small", null, m.email)); row.appendChild(who);
          var right = el("div", "switches"), more = el("div", "perms"), toggle = el("button", "linkish", "Permissions"); toggle.type = "button";
          function patch(body, undo, done) {
            authed(function (t) { return call("/rest/v1/member?tenant_id=eq." + c.id + "&user_id=eq." + m.user_id, { method: "PATCH", body: body, prefer: "return=representation" }, t); })
              .then(function (x) { if (x.ok && x.data && x.data.length) { say("Saved."); if (done) done(); } else { undo(); say(x.data && x.data.message ? x.data.message : "That change was not allowed.", true); } });
          }
          function showPerms() { toggle.hidden = m.is_admin; if (m.is_admin) more.hidden = true; }
          right.appendChild(roleChooser(m.is_admin, "r" + m.user_id, function (admin, undo) { patch({ is_admin: admin }, undo, function () { m.is_admin = admin; showPerms(); }); }));
          PERMS.forEach(function (k) {
            var l = el("label"), i = document.createElement("input"); i.type = "checkbox"; i.checked = !!m[k[0]]; i.id = "p" + m.user_id + k[0];
            l.appendChild(i); l.appendChild(document.createTextNode(k[1])); more.appendChild(l);
            i.addEventListener("change", function () { var b = {}; b[k[0]] = i.checked; patch(b, function () { i.checked = !i.checked; }); });
          });
          more.hidden = true; toggle.addEventListener("click", function () { more.hidden = !more.hidden; });
          right.appendChild(toggle); showPerms();
          right.appendChild(twoClick("Remove", "Click again to remove", function () {
            authed(function (t) { return call("/rest/v1/member?tenant_id=eq." + c.id + "&user_id=eq." + m.user_id, { method: "DELETE", prefer: "return=representation" }, t); })
              .then(function (x) { if (x.ok && x.data && x.data.length) { say("Removed."); refresh(); } else say(x.data && x.data.message ? x.data.message : "That person could not be removed.", true); });
          }));
          row.appendChild(right); row.appendChild(more); list.appendChild(row);
        });
        inv.forEach(function (i) {
          var row = el("div", "person"), who = el("div"), b = el("b", null, i.display_name || i.email); b.appendChild(el("span", "tag quiet", "Invited")); who.appendChild(b);
          var may = i.is_admin ? "Admin" : "User";
          who.appendChild(el("small", null, i.email + " · " + may)); row.appendChild(who);
          var right = el("div", "switches");
          right.appendChild(twoClick("Withdraw", "Click again to withdraw", function () {
            authed(function (t) { return call("/rest/v1/invite?id=eq." + i.id, { method: "DELETE" }, t); }).then(function () { say("Invitation withdrawn."); refresh(); });
          }));
          row.appendChild(right); list.appendChild(row);
        });
      }).catch(function () {});
    }
    var f = document.createElement("form"); f.className = "invite"; f.noValidate = true; f.appendChild(el("h3", null, "Invite someone"));
    var fields = el("div", "fields"), a = el("div"), b2 = el("div"), n = document.createElement("input"), e = document.createElement("input"), note = el("p", "note");
    n.type = "text"; n.placeholder = "Keith"; n.id = "n" + c.id; n.autocomplete = "off"; e.type = "email"; e.placeholder = "keith@company.com"; e.id = "e" + c.id; e.autocomplete = "off";
    var ln = el("label", null, "Name"); ln.htmlFor = n.id; var le = el("label", null, "Work email"); le.htmlFor = e.id;
    a.appendChild(ln); a.appendChild(n); b2.appendChild(le); b2.appendChild(e); fields.appendChild(a); fields.appendChild(b2); f.appendChild(fields);
    var role = roleChooser(false, "ir" + c.id, null); f.appendChild(role);
    f.appendChild(el("p", "hint", "An admin can do everything and manage this list. A user can answer questions and work on forum threads; an admin can change that later."));
    var go = el("button", "btn", "Send invitation"); go.type = "submit"; f.appendChild(go); f.appendChild(note); p.appendChild(f);
    f.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var mail = e.value.trim().toLowerCase();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(mail)) { note.textContent = "That does not look like an email address."; note.className = "note bad"; return; }
      var body = role.isAdmin() ? { is_admin: true } : Object.assign({ is_admin: false }, DEFAULTS); body.email = mail; body.display_name = n.value.trim(); body.tenant_id = c.id;
      go.disabled = true; note.className = "note"; note.textContent = "Sending…";
      authed(function (t) { return call("/api/invite", { method: "POST", body: body, own: true }, t); }).then(function (x) {
        go.disabled = false;
        if (x.ok && x.data && x.data.ok) { note.textContent = x.data.emailed ? "Invitation emailed to " + mail + "." : "Added. " + mail + " already has an account, so no email was sent: ask them to sign in."; n.value = ""; e.value = ""; role.set(false); refresh(); }
        else { note.textContent = (x.data && x.data.message) || "That invitation could not be sent."; note.className = "note bad"; }
      }).catch(function () { go.disabled = false; });
    });
    box.appendChild(p); refresh();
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
    (s ? call("/auth/v1/logout", { method: "POST", body: {} }, s.access_token) : Promise.resolve()).catch(function () {}).then(function () { $("email").value = ""; $("panels").textContent = ""; signin("You are signed out.", false); });
  });

  var h = fromHash();
  if (h && h.error) { save(null); signin("That link has expired or has already been used. Enter your email for a new one.", true); }
  else {
    if (h) save(h);
    fresh(load()).then(function (s) { if (s) return home(s); save(null); signin(); }).catch(function () { signin("We could not reach the service. Please try again.", true); });
  }
})();
