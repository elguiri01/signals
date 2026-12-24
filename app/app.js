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
      .then(function (r) { return r.text().then(function (t) { var d = null; try { d = t ? JSON.parse(t) : null; } catch (e) {} return { ok: r.ok, status: r.status, data: d, range: r.headers.get("content-range") || "" }; }); });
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
        var ag = am.map(function (m) { var a = agencies.filter(function (x) { return x.id === m.agency_id; })[0]; return a ? a.name + (m.is_admin ? " (agency admin)" : " (agency)") : null; }).filter(Boolean);
        $("who").textContent = "Signed in as " + email + (ag.length ? " · " + ag.join(", ") : "") + ".";
        var box = $("panels"); box.textContent = "";
        if (!companies.length) {
          var p = el("div", "panel"); p.appendChild(el("h2", null, "No access yet"));
          p.appendChild(el("p", null, ag.length ? "Your agency looks after no companies yet." : "This address is not attached to a company. Ask your admin to invite " + email + ", then sign in again.")); box.appendChild(p);
        } else {
          $("v-home").classList.add("wide");
          var me = { uid: uid, agencies: am.map(function (m) { return m.agency_id; }), mem: mem }, holder = el("div");
          if (companies.length > 1) {
            var sel = document.createElement("select"); sel.className = "pick"; sel.setAttribute("aria-label", "Company");
            companies.forEach(function (c, i) { var o = el("option", null, c.name); o.value = i; sel.appendChild(o); });
            sel.addEventListener("change", function () { holder.textContent = ""; workspace(companies[sel.value], me, holder); }); box.appendChild(sel);
          }
          box.appendChild(holder); workspace(companies[0], me, holder);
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

  // ---- The workspace: one company, its contradictions and its facts.
  function workspace(c, me, box) {
    var m = me.mem.filter(function (x) { return x.tenant_id === c.id; })[0] || null, agency = me.agencies.indexOf(c.agency_id) >= 0;
    var canAnswer = !!m && (m.is_admin || m.can_answer), canVerify = !!m && (m.is_admin || m.can_verify), manage = agency || (!!m && m.is_admin);
    var wrap = el("div", "ws"), bar = el("div", "tabs"), pane = el("div", "pane"), names = {};
    wrap.appendChild(el("h2", "ws-name", c.name)); bar.setAttribute("role", "tablist"); wrap.appendChild(bar); wrap.appendChild(pane); box.appendChild(wrap);
    var T = "tenant_id=eq." + c.id;
    var tabs = [{ label: "Contradictions", open: conflicts, count: "/rest/v1/fact_conflict?select=id&" + T + "&resolved_at=is.null&limit=1" },
                { label: "Unverified facts", open: function () { facts("draft"); }, count: "/rest/v1/fact?select=id&" + T + "&status=eq.draft&limit=1" },
                { label: "Verified facts", open: function () { facts("verified"); }, count: "/rest/v1/fact?select=id&" + T + "&status=eq.verified&limit=1" }];
    if (manage) tabs.push({ label: "People", open: function () { people(c, me.uid, pane); } });
    tabs.forEach(function (t, i) {
      t.btn = el("button", "tab", t.label); t.btn.type = "button"; t.btn.setAttribute("role", "tab"); t.n = el("span", "count", ""); t.btn.appendChild(t.n);
      t.btn.addEventListener("click", function () { select(i); }); bar.appendChild(t.btn);
    });
    function select(i) { tabs.forEach(function (t, j) { t.btn.classList.toggle("on", i === j); t.btn.setAttribute("aria-selected", i === j); }); pane.textContent = ""; tabs[i].open(); }
    function counts() {
      tabs.forEach(function (t) { if (!t.count) return; authed(function (tk) { return call(t.count, { prefer: "count=exact" }, tk); }).then(function (r) { var n = (r.range.split("/")[1] || ""); t.n.textContent = n === "" || n === "*" ? "" : Number(n).toLocaleString("en-GB"); }).catch(function () {}); });
    }
    function notice(text) { pane.appendChild(el("p", "notice", text)); }
    function readOnly(what) { return agency ? "You are signed in for the agency. Only someone at " + c.name + " can " + what + "." : "You can read these. Ask your admin if you need to " + what.replace("these", "them") + "."; }
    function sources(f, into) {
      (f.fact_source || []).slice(0, 2).forEach(function (s) {
        var d = el("div", "src"); d.appendChild(el("span", "doc", s.document ? s.document.title : "Answer from the company"));
        if (s.quote) d.appendChild(el("q", null, s.quote.length > 240 ? s.quote.slice(0, 240) + "…" : s.quote)); into.appendChild(d);
      });
      if ((f.fact_source || []).length > 2) into.appendChild(el("div", "src", "and " + ((f.fact_source || []).length - 2) + " more sources"));
    }
    function fail(x, fallback) { var t = (x && x.data && x.data.message) || fallback; t = t.charAt(0).toUpperCase() + t.slice(1); return /[.!?]$/.test(t) ? t : t + "."; }

    function conflicts() {
      if (!canAnswer) notice(readOnly("settle these"));
      var F = "id,statement,status,fact_source(quote,document(title))";
      authed(function (tk) { return call("/rest/v1/fact_conflict?select=id,note,question(body),a:fact!fact_conflict_tenant_id_fact_a_fkey(" + F + "),b:fact!fact_conflict_tenant_id_fact_b_fkey(" + F + ")&" + T + "&resolved_at=is.null&order=id", null, tk); }).then(function (r) {
        var rows = r.data || [];
        if (!rows.length) return pane.appendChild(el("p", "empty", "No contradictions to settle. When two of your documents disagree, the question appears here."));
        rows.forEach(function (k) {
          var card = el("div", "conflict"), msg = el("p", "note");
          card.appendChild(el("h3", null, (k.question && k.question.body) || "Which of these is right?"));
          if (k.note) card.appendChild(el("p", "why", k.note));
          var pair = el("div", "pair");
          [["a", k.a], ["b", k.b]].forEach(function (x) {
            var f = x[1] || {}, side = el("div", "side"); side.appendChild(el("span", "letter", x[0].toUpperCase()));
            side.appendChild(el("p", "stmt", f.statement || "")); if (f.status === "retired") side.appendChild(el("span", "tag quiet", "Already set aside"));
            sources(f, side);
            if (canAnswer) { var b = el("button", "btn small", "This one is right"); b.type = "button"; b.addEventListener("click", function () { settle(x[0], ""); }); side.appendChild(b); }
            pair.appendChild(side);
          });
          card.appendChild(pair);
          if (canAnswer) {
            var alt = el("div", "alt"), both = el("button", "linkish", "Both are right"), neither = el("button", "linkish", "Neither is right"), more = el("div", "more"), ta = document.createElement("textarea"), save = el("button", "btn small", "Save"), mode = "";
            both.type = neither.type = save.type = "button"; more.hidden = true; ta.rows = 2; more.appendChild(ta); more.appendChild(save);
            function open(md) { mode = md; more.hidden = false; ta.placeholder = md === "both" ? "Why both hold, for example different versions (optional)" : "What is the right answer? Write it as one plain sentence."; ta.focus(); }
            both.addEventListener("click", function () { open("both"); }); neither.addEventListener("click", function () { open("neither"); });
            save.addEventListener("click", function () { if (mode === "neither" && !ta.value.trim()) { msg.textContent = "Please write the right answer first."; msg.className = "note bad"; return; } settle(mode, ta.value.trim()); });
            alt.appendChild(both); alt.appendChild(neither); card.appendChild(alt); card.appendChild(more);
          }
          card.appendChild(msg);
          function settle(choice, note) {
            card.classList.add("busy");
            authed(function (tk) { return call("/rest/v1/rpc/resolve_conflict", { method: "POST", body: { p_conflict: k.id, p_choice: choice, p_note: note } }, tk); }).then(function (x) {
              card.classList.remove("busy");
              if (!x.ok) { msg.textContent = fail(x, "That could not be saved"); msg.className = "note bad"; return; }
              card.textContent = ""; card.classList.add("done"); card.appendChild(el("p", "note", "Settled. Thank you.")); counts();
            }).catch(function () { card.classList.remove("busy"); });
          }
          pane.appendChild(card);
        });
      }).catch(function () {});
    }

    function facts(status) {
      var verified = status === "verified";
      if (!canVerify) notice(readOnly(verified ? "change these" : "verify these"));
      var tools = el("div", "tools"), prod = document.createElement("select"), find = document.createElement("input"), list = el("div", "facts"), foot = el("div", "foot"), more = el("button", "btn small", "Show more"), shown = 0, total = 0;
      prod.setAttribute("aria-label", "Product"); prod.appendChild(el("option", null, "All products")); prod.firstChild.value = "";
      find.type = "search"; find.placeholder = "Search these facts"; find.setAttribute("aria-label", "Search"); more.type = "button";
      tools.appendChild(prod); tools.appendChild(find); pane.appendChild(tools); pane.appendChild(list); foot.appendChild(more); pane.appendChild(foot);
      authed(function (tk) { return Promise.all([call("/rest/v1/entity?select=id,name&" + T + "&status=in.(active,proposed)&order=name", null, tk), call("/rest/v1/member?select=user_id,display_name,email&" + T, null, tk)]); }).then(function (r) {
        (r[0].data || []).forEach(function (e) { var o = el("option", null, e.name); o.value = e.id; prod.appendChild(o); });
        (r[1].data || []).forEach(function (p) { names[p.user_id] = p.display_name || p.email; });
      }).catch(function () {});
      function load(reset) {
        if (reset) { shown = 0; list.textContent = ""; }
        var q = "/rest/v1/fact?select=id,statement,verified_by,verified_at,entity(name),fact_source(quote,document(title))&" + T + "&status=eq." + status + (prod.value ? "&entity_id=eq." + prod.value : "");
        var term = find.value.trim().replace(/[*(),%]/g, " "); if (term) q += "&statement=ilike.*" + encodeURIComponent(term) + "*";
        q += "&order=" + (verified ? "verified_at.desc" : "entity_id,attribute,id") + "&limit=25&offset=" + shown;
        more.disabled = true;
        authed(function (tk) { return call(q, { prefer: "count=exact" }, tk); }).then(function (r) {
          var rows = r.data || []; total = Number(r.range.split("/")[1]) || 0;
          if (reset && !rows.length) list.appendChild(el("p", "empty", verified ? "Nothing verified yet. A fact moves here when someone at the company confirms it." : "Nothing here matches."));
          rows.forEach(row); shown += rows.length; more.disabled = false; more.hidden = shown >= total;
        }).catch(function () { more.disabled = false; });
      }
      function row(f) {
        var d = el("div", "fact"), body = el("div"), act = el("div", "acts"), msg = el("span", "note");
        body.appendChild(el("p", "stmt", f.statement)); body.appendChild(el("span", "ent", f.entity ? f.entity.name : "")); sources(f, body);
        if (verified && f.verified_at) body.appendChild(el("span", "by", "Verified by " + (names[f.verified_by] || "a colleague") + ", " + new Date(f.verified_at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })));
        function change(bodyJson, label) {
          d.classList.add("busy");
          authed(function (tk) { return call("/rest/v1/fact?id=eq." + f.id, { method: "PATCH", body: bodyJson, prefer: "return=representation" }, tk); }).then(function (x) {
            d.classList.remove("busy");
            if (x.ok && x.data && x.data.length) { d.textContent = ""; d.classList.add("done"); d.appendChild(el("span", "note", label)); total -= 1; shown -= 1; counts(); }
            else { msg.textContent = fail(x, "That change was not allowed"); msg.className = "note bad"; }
          }).catch(function () { d.classList.remove("busy"); });
        }
        function button(label, cls, fn) { var b = el("button", cls, label); b.type = "button"; b.addEventListener("click", fn); act.appendChild(b); }
        if (!verified && canVerify) button("Correct", "btn small", function () { change({ status: "verified", verified_by: me.uid, verified_at: new Date().toISOString() }, "Verified."); });
        if (!verified && (canVerify || manage)) button("Wrong", "linkish", function () { change({ status: "retired" }, "Set aside."); });
        if (verified && canVerify) button("Undo", "linkish", function () { change({ status: "draft", verified_by: null, verified_at: null }, "Moved back to unverified."); });
        act.appendChild(msg); d.appendChild(body); d.appendChild(act); list.appendChild(d);
      }
      var timer; find.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { load(true); }, 350); });
      prod.addEventListener("change", function () { load(true); }); more.addEventListener("click", function () { load(false); });
      load(true);
    }
    counts(); select(0);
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
