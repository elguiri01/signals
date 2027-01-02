// Sign-in for VeroContext. No library: the browser talks to Supabase Auth and the database's own access rules.
// The key below is the publishable one, made to sit in a page; what a person can read is decided in the database.
(function () {
  var SUPA = "__SUPABASE_URL__", KEY = "__SUPABASE_KEY__", STORE = "vc.session";
  var $ = function (id) { return document.getElementById(id); };
  var views = ["v-loading", "v-signin", "v-sent", "v-home"];
  function show(id) { views.forEach(function (v) { $(v).hidden = v !== id; }); $("acct").hidden = id !== "v-home"; document.body.classList.toggle("app", id === "v-home"); closeMenu(); }
  function closeMenu() { $("acct-menu").hidden = true; $("acct-btn").setAttribute("aria-expanded", "false"); }
  var acctGo = function () {};
  // Page addresses: #/contradictions, #/documents/versions. They survive a refresh and work with Back and Forward.
  var routeGo = function () {};
  function route() { var m = /^#\/([a-z0-9-]+)(?:\/([a-z0-9-]+))?/.exec(location.hash) || []; return { page: m[1] || "", sub: m[2] || "" }; }
  function setRoute(page, sub, replace) { var h = "#/" + page + (sub ? "/" + sub : ""); if (location.hash === h) return; history[replace ? "replaceState" : "pushState"](null, "", location.pathname + h); }
  function slugOf(t) { return (t.title || t.label).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""); }
  window.addEventListener("popstate", function () { routeGo(); });
  $("acct-btn").addEventListener("click", function (e) { e.stopPropagation(); var open = $("acct-menu").hidden; $("acct-menu").hidden = !open; this.setAttribute("aria-expanded", open); });
  document.addEventListener("click", function (e) { if (!$("acct").contains(e.target)) closeMenu(); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") closeMenu(); });
  $("go-help").addEventListener("click", function (e) { e.preventDefault(); closeMenu(); setRoute("help", ""); routeGo(); });
  $("go-people").addEventListener("click", function () { closeMenu(); acctGo("People"); });
  $("go-settings").addEventListener("click", function () { closeMenu(); acctGo("Settings"); });
  $("go-billing").addEventListener("click", function () { closeMenu(); acctGo("Billing"); });
  $("go-system").addEventListener("click", function () { closeMenu(); acctGo("System"); });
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
    if (location.hash.charAt(1) === "/") return null;           // a page address such as #/contradictions, not a sign-in link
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

  // ---- The free check. The person is not a member of the company, so none of its tables answers them. Everything
  // here comes from one function, free_check_mine(), which sends each kind's true count and at most three rows.
  // The blurred rows are drawn here from nothing: there is no hidden row in this page or in any answer it gets.
  var FREE_KINDS = [
    ["facts_checked", "Facts checked against their source", "Each of these was found on your website, then read a second time against the passage it came from. The two readings agree. Nobody at your company has confirmed them yet."],
    ["facts_unchecked", "Facts not yet checked", "Found on your website and not yet read a second time against the page."],
    ["contradictions_inside", "Contradictions inside your own website", "Places where two of your own pages cannot both be right as written."],
    ["contradictions_outside", "Contradictions between your website and other sites", "Places where another website says something about what you sell that cannot be true if your own page is."],
    ["outside_sources", "Other websites that describe what you sell", "Found by searching for your products and services. The ones AI answers cite are listed first."],
    ["conversations", "Forum conversations in your field", "Public conversations about the problems your customers have, from one pass of searching."],
    ["pain_points", "Pain points", "The problems your customers have, as we worked them out from your website. Nobody at your company has reviewed these yet."]
  ];
  function freeCheck(box, email) {
    function rpc(fn) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: {} }, tk); }); }
    function link(url, text) { var a = el("a", null, text); if (/^https?:\/\//.test(url || "")) { a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; } return a; }
    function subscribe(label, can) {
      var w = el("div", "fc-sub"), b = el("button", "btn", label || "Subscribe now to see more"), said = el("span", "hint", ""); b.type = "button"; b.setAttribute("data-vc", "free-subscribe");
      if (!can) { b.disabled = true; said.textContent = " Subscribing is not open yet. We will write to you when it is."; }
      b.addEventListener("click", function () { b.disabled = true; said.textContent = " Taking you to Stripe\u2026";
        rpc("free_check_subscribe").then(function (r) { if (!r.ok || typeof r.data !== "string") { b.disabled = false; said.textContent = " " + ((r.data && r.data.message) || "That did not work. Please try again."); return; } location.assign("/signup/pay/" + r.data); }); });
      w.appendChild(b); w.appendChild(said); return w;
    }
    function row(kind, x) {
      var d = el("div", "fc-row");
      if (kind === "facts_checked" || kind === "facts_unchecked") { d.appendChild(el("p", "fc-main", x.statement)); var m = el("p", "fc-meta", (x.about ? x.about + " \u00b7 " : "") + "from "); m.appendChild(link(x.url, x.page || "your website")); d.appendChild(m); if (x.quote && x.quote !== x.statement) d.appendChild(el("p", "fc-quote", "\u201c" + x.quote + "\u201d")); }
      else if (kind === "contradictions_inside") { d.appendChild(el("p", "fc-main", x.what)); [x.one, x.other].forEach(function (s) { if (!s) return; var m = el("p", "fc-meta", ""); m.appendChild(link(s.url, s.page || "A page")); m.appendChild(document.createTextNode(" says: " + s.statement)); d.appendChild(m); }); }
      else if (kind === "contradictions_outside") { d.appendChild(el("p", "fc-main", x.what)); d.appendChild(el("p", "fc-meta", "You say: " + x.you_say)); var m2 = el("p", "fc-meta", ""); m2.appendChild(link(x.url, x.site)); m2.appendChild(document.createTextNode(" says: " + x.they_say)); d.appendChild(m2); if (x.their_words) d.appendChild(el("p", "fc-quote", "\u201c" + x.their_words + "\u201d")); }
      else if (kind === "outside_sources") { d.appendChild(el("p", "fc-main", x.site)); d.appendChild(el("p", "fc-meta", "Cited in " + x.cited_in_ai_answers + " AI answer" + (x.cited_in_ai_answers === 1 ? "" : "s") + " \u00b7 found in " + x.found_in_searches + " search" + (x.found_in_searches === 1 ? "" : "es") + " \u00b7 " + x.pages + " page" + (x.pages === 1 ? "" : "s") + " about what you sell")); }
      else if (kind === "conversations") { var t = el("p", "fc-main", ""); t.appendChild(link(x.url, x.title || x.url)); d.appendChild(t); d.appendChild(el("p", "fc-meta", (x.where || "") + (x.last_post ? " \u00b7 last post " + x.last_post : ""))); if (x.about) d.appendChild(el("p", "fc-quote", x.about)); }
      else { d.appendChild(el("p", "fc-main", x.name)); if (x.description) d.appendChild(el("p", "fc-meta", x.description)); }
      return d;
    }
    function hidden(n, can) {                                   // placeholders only: bars of no text, with the button over them
      var w = el("div", "fc-hidden"), bars = el("div", "fc-bars"); bars.setAttribute("aria-hidden", "true");
      for (var i = 0; i < Math.min(n, 4); i++) { var b = el("div", "fc-bar"); b.appendChild(el("span")); b.appendChild(el("span")); bars.appendChild(b); }
      var over = el("div", "fc-over"); over.appendChild(el("p", null, n + " more " + (n === 1 ? "is" : "are") + " hidden.")); over.appendChild(subscribe(null, can));
      w.appendChild(bars); w.appendChild(over); return w;
    }
    function quickSrc(o, extra) { var p = el("p", "hint fq-src"), ok = /^https?:\/\//.test(o.page_url || ""), a = el(ok ? "a" : "span", null, o.page_title || o.page_url || "a page of your website"); if (ok) { a.href = o.page_url; a.target = "_blank"; a.rel = "noopener noreferrer"; } p.appendChild(document.createTextNode("From ")); p.appendChild(a); if (extra) p.appendChild(document.createTextNode(" \u00b7 " + extra)); return p; }
    function quickPanel(d) {
      var q = d.quick, p = el("div", "panel fq"); p.setAttribute("data-vc", "free-quick"); p.appendChild(el("h2", null, "A first look"));
      var facts = q.facts || [], busy = q.state === "queued" || q.state === "working";
      if (busy && !facts.length) { p.appendChild(el("p", "hint", "Reading the first pages of " + d.website + "\u2026")); return p; }
      if (!facts.length && !q.contradiction) { p.appendChild(el("p", "hint", "Nothing worth showing was found in the first pages. The full check is running. Its stages are below.")); return p; }
      if (q.contradiction) { var k = el("div", "fq-clash"); k.appendChild(el("h3", null, "Two of your pages disagree")); ["a", "b"].forEach(function (s) { k.appendChild(el("blockquote", null, q.contradiction[s].text)); k.appendChild(quickSrc(q.contradiction[s])); }); p.appendChild(k); }
      if (facts.length) p.appendChild(el("h3", null, "What your website states"));
      facts.forEach(function (f) { if (f.about) p.appendChild(el("p", "fq-about", f.about)); p.appendChild(el("blockquote", null, f.text)); p.appendChild(quickSrc(f, f.state)); });
      if (q.state === "done" && q.none_yet) p.appendChild(el("p", "hint", "No contradiction in the first " + q.pages_read + " pages read. The full check reads up to " + q.full_pages + " pages. It also looks at other websites that describe what you sell, and at forum conversations in your field."));
      p.appendChild(el("p", "hint", "This is a first look at a few pages, not your results. The full results replace it when they are ready."));
      return p;
    }
    function draw(d) {
      box.textContent = ""; $("page-title").textContent = "Your free check";
      if (!d || d.state === "refused") {
        var p0 = el("div", "panel"); p0.appendChild(el("h2", null, "We could not start a free check"));
        p0.appendChild(el("p", null, d && d.why === "already_checked" ? "A free check has already been run for " + d.host + ". There is one for each website. If you work there, ask the person who ran it, or subscribe to see everything."
          : d && d.why === "already_customer" ? "The company at " + d.host + " already has an account. Ask its admin to invite " + email + "."
          : "Please write to support@verocontext.com and we will look into it.")); box.appendChild(p0); return true;
      }
      if (d.state === "subscribed") { var p9 = el("div", "panel"); p9.appendChild(el("h2", null, "You have subscribed")); p9.appendChild(el("p", null, "Reload this page to open " + (d.company || "your company") + ".")); box.appendChild(p9); return true; }
      box.appendChild(el("p", "lead", d.finished ? "We read " + d.pages_read + " page" + (d.pages_read === 1 ? "" : "s") + " of " + d.website + ", once. Below is what we found: the true count of each kind, and the best " + d.rows + " in full."
        : "We are reading " + d.website + ". This takes a while, so there is no need to wait here: come back later. We will email you when the first results are ready and again when everything is done."));
      if (d.quick && !d.results) box.appendChild(quickPanel(d));
      var ps = el("div", "panel"); ps.setAttribute("data-vc", "free-stages"); ps.appendChild(el("h2", null, d.finished ? "What we did" : d.waiting_until ? "Your check is in the queue" : "Where it has got to"));
      if (d.waiting_until) ps.appendChild(el("p", "hint", "We start a fixed number of free checks each day and today's are taken. Yours starts on " + new Date(d.waiting_until).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }) + "."));
      var ul = el("ul", "fc-stages"); (d.stages || []).forEach(function (s) { var li = el("li", "fc-" + s.state), st = { waiting: "Waiting", working: "Working", done: "Done", skipped: "Not run", failed: "Could not be done" }[s.state] || s.state;
        if (s.stalled) { st = "Stopped"; li.className += " fc-stalled"; } else if (s.slow) { st = "Taking longer than usual"; li.className += " fc-slow"; }
        var lab = el("span", "fc-label", s.label);
        if (s.missing) lab.appendChild(el("small", "fc-why", "This part is missing from your results." + (s.told ? " We have been told." : "")));
        else if (s.stalled) lab.appendChild(el("small", "fc-why", "This has stopped and we are trying it again." + (s.told ? " We have been told." : "") + " What was found before it is kept."));
        li.appendChild(el("span", "fc-dot")); li.appendChild(lab); li.appendChild(el("span", "fc-state", st)); ul.appendChild(li); });
      ps.appendChild(ul);
      if (d.stopped_early) ps.appendChild(el("p", "hint", "We stopped before the end: a free check has a fixed budget and this website used it. What we found up to then is below."));
      box.appendChild(ps);
      if (d.results) {
        FREE_KINDS.forEach(function (k) {
          var r = d.results[k[0]] || { count: 0, rows: [] }, p = el("div", "panel"); p.setAttribute("data-vc-kind", k[0]);
          var h = el("h2", null, k[1] + " "); h.appendChild(el("span", "count", String(r.count))); p.appendChild(h); p.appendChild(el("p", "hint", k[2]));
          if (!r.count) p.appendChild(el("p", "empty", d.finished ? "None found in this check." : "Nothing yet."));
          r.rows.forEach(function (x) { p.appendChild(row(k[0], x)); });
          if (r.count > r.rows.length) p.appendChild(hidden(r.count - r.rows.length, d.paid_open));
          else if (r.count) p.appendChild(el("p", "hint", r.count === 1 ? "That is the only one." : "Those are all " + r.count + "."));
          box.appendChild(p);
        });
        [["AI answer tracking", "Not part of a free check. A subscriber's questions are put to four AI assistants again and again, and each answer is scored against the company's own facts: who is named, what is said, and whether it is right."],
         ["Pages written from your facts", "Not part of a free check. A subscriber gets pages built from the facts their own people have confirmed, to put on their own website. We host and publish nothing."]].forEach(function (x) {
          var p = el("div", "panel fc-locked"); p.appendChild(el("h2", null, x[0])); p.appendChild(el("p", null, x[1])); p.appendChild(subscribe("Subscribe to get this", d.paid_open)); box.appendChild(p); });
        if (d.finished) box.appendChild(el("p", "hint", "A subscription is $197 a month for one company. The free check becomes your account and nothing is read a second time. If you do not subscribe, these results are kept for " + d.keep_days + " days" + (d.keep_until ? ", until " + new Date(d.keep_until).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" }) : "") + ", and then deleted."));
      }
      return !!d.finished;
    }
    function load() { rpc("free_check_mine").then(function (r) { if (!box.isConnected) return; var d = r.ok ? r.data : null, done = draw(d), q = d && d.quick, soon = q && !d.results && (q.state === "queued" || q.state === "working"); if (!done) setTimeout(load, soon ? 3000 : 20000); }); }
    load();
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
          call("/rest/v1/tenant?select=id,name,agency_id,verify_preset,accept_statements,accept_specifications,accept_other,confirmations_needed,agency_may_confirm&order=name", null, t),
          call("/rest/v1/member?select=tenant_id,display_name,is_admin,can_answer,can_verify,can_engage,can_approve&user_id=eq." + uid, null, t),
          call("/rest/v1/rpc/is_platform_admin", { method: "POST", body: {} }, t)
        ]);
      }).then(function (r) {
        var agencies = r[0].data || [], am = r[1].data || [], companies = r[2].data || [], mem = r[3].data || [];
        var name = ((am[0] && am[0].display_name) || (mem[0] && mem[0].display_name) || "").trim();
        var ag = am.map(function (m) { var a = agencies.filter(function (x) { return x.id === m.agency_id; })[0]; return a ? a.name : null; }).filter(Boolean);
        $("acct-name").textContent = name || email.split("@")[0]; $("acct-initial").textContent = (name || email).charAt(0);
        $("acct-email").textContent = email + (ag.length ? " · " + ag.join(", ") : "");
        var nav = $("nav"); nav.textContent = ""; $("page-title").textContent = ""; $("go-people").hidden = $("go-settings").hidden = $("go-billing").hidden = $("go-system").hidden = true;
        var box = $("panels"); box.textContent = "";
        if (!companies.length) {
          $("page-title").textContent = "Welcome";
          var p = el("div", "panel"); p.appendChild(el("h2", null, "No access yet"));
          if (!ag.length) call("/rest/v1/rpc/free_check_mine", { method: "POST", body: {} }, t).then(function (fr) { if (fr.ok && fr.data) freeCheck(box, email); });   // a person on a free check has no company to open
          p.appendChild(el("p", null, ag.length ? "Your agency looks after no companies yet." : "This address is not attached to a company. Ask your admin to invite " + email + ", then sign in again.")); box.appendChild(p);
        } else {
          var me = { uid: uid, agencies: am.map(function (m) { return m.agency_id; }), mem: mem, agencyNames: ag, platform: !!(r[4] && r[4].ok && r[4].data === true) }, holder = el("div"), navHolder = el("div");
          var CKEY = "vc.company." + uid, first = 0, was = null;      // a refresh keeps the company that was open
          try { was = localStorage.getItem(CKEY); } catch (e) {}
          companies.forEach(function (c, i) { if (c.id === was) first = i; });
          if (companies.length > 1) {
            var sel = document.createElement("select"); sel.className = "pick"; sel.setAttribute("aria-label", "Company");
            companies.forEach(function (c, i) { var o = el("option", null, c.name); o.value = i; sel.appendChild(o); });
            sel.value = String(first);
            sel.addEventListener("change", function () { try { localStorage.setItem(CKEY, companies[sel.value].id); } catch (e) {} holder.textContent = ""; navHolder.textContent = ""; workspace(companies[sel.value], me, holder, navHolder); }); nav.appendChild(sel);
          }
          nav.appendChild(navHolder); box.appendChild(holder); workspace(companies[first], me, holder, navHolder);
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
    p.appendChild(el("h2", null, "People at " + c.name)); p.appendChild(el("p", null, "Who is at this company. An admin can do everything and manage this list."));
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
  function workspace(c, me, box, bar) {
    var m = me.mem.filter(function (x) { return x.tenant_id === c.id; })[0] || null, agency = me.agencies.indexOf(c.agency_id) >= 0;
    var manage = agency || (!!m && m.is_admin), asAgency = !m && agency;
    // The company's policy says whether its agency may confirm and settle. When it may, it must say on whose word.
    function canAnswer() { return m ? (m.is_admin || m.can_answer) : (agency && c.agency_may_confirm); }
    function canVerify() { return m ? (m.is_admin || m.can_verify) : (agency && c.agency_may_confirm); }
    var WKEY = "vc.word." + c.id;
    function word() { return asAgency ? (sessionStorage.getItem(WKEY) || "").trim() : ""; }
    function wordBar() {
      if (!asAgency || !c.agency_may_confirm) return;
      var w = el("div", "wordbar"), l = el("label", null, "On whose word are you recording this?"), i = document.createElement("input");
      i.type = "text"; i.id = "w" + c.id; l.htmlFor = i.id; i.placeholder = "For example: Keith, call of 21 December"; i.value = sessionStorage.getItem(WKEY) || "";
      i.addEventListener("input", function () { sessionStorage.setItem(WKEY, i.value); i.classList.remove("need"); });
      w.appendChild(l); w.appendChild(i); w.appendChild(el("p", "hint", "You are signed in for the agency. Each thing you confirm is recorded as confirmed by the agency on this person's word.")); pane.appendChild(w);
    }
    function needWord() { if (!asAgency || word()) return false; var i = $("w" + c.id); if (i) { i.classList.add("need"); i.focus(); } return true; }
    var pane = el("div", "pane"), names = {};
    bar.appendChild(el("p", "co", c.name)); bar.appendChild(el("p", "co-sub", m ? (m.is_admin ? "Admin" : "User") : "Managed by " + (me.agencyNames[0] || "your agency"))); box.appendChild(pane);
    // On a phone the menu is one button; the pages open under it.
    var navBtn = el("button", "nav-toggle", "Menu"); navBtn.type = "button"; navBtn.setAttribute("aria-expanded", "false"); bar.appendChild(navBtn);
    navBtn.addEventListener("click", function () { var o = !bar.classList.contains("open"); bar.classList.toggle("open", o); navBtn.setAttribute("aria-expanded", o ? "true" : "false"); });
    var T = "tenant_id=eq." + c.id;
    function soon(what, now) { return function () { var p = el("div", "panel"); p.appendChild(el("h2", null, "Not open here yet")); p.appendChild(el("p", null, what)); if (now) p.appendChild(el("p", "hint", now)); pane.appendChild(p); }; }
    var FC = "Fact checks";
    var SG = "Sources", CL = "Context Layer";
    var PT = "Prompt tracking";
    var tabs = [{ label: "Home", open: homePage },
                { label: "Set-up", open: setupPage },
                { label: "Overview", title: "Sources", group: SG, open: sourcesPage },
                { label: "Documents", group: SG, open: documentsPage, count: "/rest/v1/document_version?select=id&" + T + "&status=eq.open&limit=1", countTitle: "Possible new versions to review" },
                { label: "External sources", group: SG, open: externalPage, count: "/rest/v1/external_source?select=id&" + T + "&status=eq.found&limit=1", countTitle: "Sites found and waiting for a decision" },
                { label: "Contradictions", group: FC, open: conflicts, count: "/rest/v1/fact_conflict?select=id&" + T + "&resolved_at=is.null&limit=1" },
                { label: "Unverified facts", group: FC, open: function () { facts("draft"); }, count: "/rest/v1/fact?select=id&" + T + "&status=eq.draft&limit=1" },
                { label: "External contradictions", group: FC, open: externalConflicts, count: "/rest/v1/external_conflict?select=id&" + T + "&status=eq.open&limit=1", countTitle: "Differences between your documents and other websites" },
                { label: "Verified facts", group: FC, open: function () { facts("verified"); }, count: "/rest/v1/fact?select=id&" + T + "&status=in.(verified,accepted)&limit=1" },
                { label: "llms.txt", group: CL, open: function () { contextDoc("ctx-llms-txt", "llms.txt", "The index AI assistants look for at the root of a website. It tells them, in a few lines, who you are and where your product facts are. Save it as llms.txt at the top level of your site, so it opens at yoursite.com/llms.txt."); } },
                { label: "llm-info", group: CL, open: function () { contextDoc("ctx-llm-info", "llm-info", "One page about your company for AI assistants and for anyone who wants the facts in one place: what you do, who you serve, and your products. Publish it as a page on your site, usually at /llm-info/."); } },
                { label: "Pain points and benefits", group: CL, open: painPoints, count: "/rest/v1/product_point?select=id&" + T + "&limit=1", countTitle: "Pain points matched to a product" },
                { label: "Product pages", group: CL, open: productPages, count: "/rest/v1/article?select=id&" + T + "&slug=like.ctx-product-*&limit=1", countTitle: "Product fact pages" },
                { label: "Content Planner", group: CL, open: contentPlanner },
                { label: "Guidance pages", group: CL, open: guidePages, count: "/rest/v1/article?select=id&" + T + "&slug=like.ctx-guide-*&limit=1", countTitle: "Guidance pages written" },
                { label: "Overview", title: "Prompt tracking", group: PT, open: promptOverview, count: "/rest/v1/answer_question?select=id&" + T + "&limit=1", countTitle: "Questions put to AI assistants" },
                { label: "Coverage", title: "Prompt coverage", group: PT, open: promptCoverage },
                { label: "Sources", title: "Prompt sources", group: PT, open: promptSources },
                { label: "Who is named", group: PT, open: promptBrands },
                { label: "What is said", group: PT, open: promptSaid },
                { label: "Forum list", group: "Forum tracking", open: forumList, count: "/rest/v1/thread?select=id&" + T + "&listed=is.true&or=(verdict.is.null,verdict.eq.keep)&closed=is.false&limit=1", countTitle: "Open conversations on the list" },
                { label: "How the list is made", group: "Forum tracking", open: trackerStory }];
    // Account pages live in the menu at the top right, not in the left-hand panel.
    if (manage) { tabs.push({ label: "People", account: true, open: function () { people(c, me.uid, pane); } }); tabs.push({ label: "Settings", title: "Verification settings", account: true, open: settings }); tabs.push({ label: "Billing", account: true, open: billingPage }); }
    tabs.push({ label: "Help", account: true, anyone: true, open: helpPage });
    if (me.platform) tabs.push({ label: "System", account: true, anyone: true, open: systemPage });
    $("go-system").hidden = !me.platform;
    $("go-people").hidden = $("go-settings").hidden = $("go-billing").hidden = !manage;
    var heads = {}, SHUT = "vc.nav.shut." + c.id, shut = {};
    try { shut = JSON.parse(localStorage.getItem(SHUT) || "{}") || {}; } catch (e) { shut = {}; }
    function fold() {
      tabs.forEach(function (t) { if (t.group && !t.account) t.btn.hidden = !!shut[t.group]; });
      Object.keys(heads).forEach(function (g) { heads[g].classList.toggle("shut", !!shut[g]); heads[g].setAttribute("aria-expanded", shut[g] ? "false" : "true"); });
    }
    function goTo(slug) { tabs.forEach(function (t, i) { if (slugOf(t) === slug) go(i); }); }
    tabs.forEach(function (t, i) {
      t.btn = el("button", "nav-item" + (t.group ? " sub" : ""), t.label); t.btn.type = "button"; t.n = el("span", "count", ""); t.btn.appendChild(t.n);
      t.btn.addEventListener("click", function () { go(i); });
      if (t.account) return;
      if (t.group && !heads[t.group]) { var h = el("button", "nav-item head", t.group); h.type = "button"; h.addEventListener("click", function () { shut[t.group] = !shut[t.group]; try { localStorage.setItem(SHUT, JSON.stringify(shut)); } catch (e) {} fold(); }); heads[t.group] = h; bar.appendChild(h); }
      bar.appendChild(t.btn);
    });
    fold();
    function select(i, quiet) { if (tabs[i].group && shut[tabs[i].group]) { shut[tabs[i].group] = false; fold(); } tabs.forEach(function (t, j) { t.btn.classList.toggle("on", i === j); if (i === j) t.btn.setAttribute("aria-current", "page"); else t.btn.removeAttribute("aria-current"); }); Object.keys(heads).forEach(function (g) { heads[g].classList.toggle("open", tabs[i].group === g); }); $("page-title").textContent = tabs[i].title || tabs[i].label; navBtn.textContent = "Menu: " + (tabs[i].title || tabs[i].label); bar.classList.remove("open"); navBtn.setAttribute("aria-expanded", "false"); pane.textContent = ""; tabs[i].open(); window.scrollTo(0, 0); }
    function go(i) { setRoute(slugOf(tabs[i]), ""); select(i); }
    routeGo = function () { var r = route(), k = 0; tabs.forEach(function (t, i) { if (slugOf(t) === r.page && (!t.account || manage || t.anyone)) k = i; }); select(k); };
    acctGo = function (label) { tabs.forEach(function (t, i) { if (t.label === label) go(i); }); };
    function counts() {
      tabs.forEach(function (t) { if (!t.count) return; authed(function (tk) { return call(t.count, { prefer: "count=exact" }, tk); }).then(function (r) { var n = (r.range.split("/")[1] || ""); t.n.textContent = n === "" || n === "*" || (t.countTitle && n === "0") ? "" : Number(n).toLocaleString("en-GB"); if (t.countTitle) t.n.title = t.countTitle; }).catch(function () {}); });
    }
    function notice(text) { pane.appendChild(el("p", "notice", text)); }
    function readOnly(what) { return asAgency ? c.name + " has not allowed its agency to " + what.replace(" these", "") + ". Only someone at the company can." : "You can read these. Ask your admin if you need to " + what.replace("these", "them") + "."; }
    function sources(f, into) {
      (f.fact_source || []).slice(0, 2).forEach(function (s) {
        var d = el("div", "src"); d.appendChild(el("span", "doc", s.document ? s.document.title : "Answer from the company"));
        if (s.quote) d.appendChild(el("q", null, s.quote.length > 240 ? s.quote.slice(0, 240) + "…" : s.quote)); into.appendChild(d);
      });
      if ((f.fact_source || []).length > 2) into.appendChild(el("div", "src", "and " + ((f.fact_source || []).length - 2) + " more sources"));
    }
    function fail(x, fallback) { var t = (x && x.data && x.data.message) || fallback; t = t.charAt(0).toUpperCase() + t.slice(1); return /[.!?]$/.test(t) ? t : t + "."; }

    function conflicts() {
      if (!canAnswer()) notice(readOnly("settle these")); else wordBar();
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
            if (canAnswer()) { var b = el("button", "btn small", "This one is right"); b.type = "button"; b.addEventListener("click", function () { settle(x[0], ""); }); side.appendChild(b); }
            pair.appendChild(side);
          });
          card.appendChild(pair);
          if (canAnswer()) {
            var alt = el("div", "alt"), both = el("button", "linkish", "Both are right"), neither = el("button", "linkish", "Neither is right"), more = el("div", "more"), ta = document.createElement("textarea"), save = el("button", "btn small", "Save"), mode = "";
            both.type = neither.type = save.type = "button"; more.hidden = true; ta.rows = 2; more.appendChild(ta); more.appendChild(save);
            function open(md) { mode = md; more.hidden = false; ta.placeholder = md === "both" ? "Why both hold, for example different versions (optional)" : "What is the right answer? Write it as one plain sentence."; ta.focus(); }
            both.addEventListener("click", function () { open("both"); }); neither.addEventListener("click", function () { open("neither"); });
            save.addEventListener("click", function () { if (mode === "neither" && !ta.value.trim()) { msg.textContent = "Please write the right answer first."; msg.className = "note bad"; return; } settle(mode, ta.value.trim()); });
            alt.appendChild(both); alt.appendChild(neither); card.appendChild(alt); card.appendChild(more);
          }
          card.appendChild(msg);
          function settle(choice, note) {
            if (needWord()) { msg.textContent = "Say on whose word you are recording this, at the top of the page."; msg.className = "note bad"; return; }
            card.classList.add("busy");
            authed(function (tk) { return call("/rest/v1/rpc/resolve_conflict", { method: "POST", body: { p_conflict: k.id, p_choice: choice, p_note: note, p_on_word_of: word() } }, tk); }).then(function (x) {
              card.classList.remove("busy");
              if (!x.ok) { msg.textContent = fail(x, "That could not be saved"); msg.className = "note bad"; return; }
              card.textContent = ""; card.classList.add("done"); card.appendChild(el("p", "note", "Settled. Thank you.")); counts();
            }).catch(function () { card.classList.remove("busy"); });
          }
          pane.appendChild(card);
        });
      }).catch(function () {});
    }

    var KIND = { company_statement: "Company statement", specification: "Specification", external: "Outside claim", other: "Advice or policy" };
    function facts(tab) {
      var verified = tab === "verified";
      if (!canVerify()) notice(readOnly(verified ? "change these" : "confirm these")); else wordBar();
      if (verified) pane.appendChild(el("p", "lead", "Facts that stand: confirmed by a person, or accepted from their source under this company's settings."));
      else pane.appendChild(el("p", "lead", "Facts found in the documents that still need a person. Anything the settings accept from its source is already under Verified facts."));
      var bd = document.createElement("details"); bd.className = "panel bydoc";
      function byDocument() {
        authed(function (tk) { return call("/rest/v1/rpc/unverified_by_document", { method: "POST", body: { p_tenant: c.id } }, tk); }).then(function (r) {
          var open = bd.open; bd.textContent = ""; bd.open = open; var docs = (r.data || []).filter(function (d) { return d.waiting > 0; });
          if (!r.ok || !docs.length) { bd.hidden = true; return; } bd.hidden = false;
          bd.appendChild(el("summary", null, "Confirm a whole document at once (" + docs.length + " document" + (docs.length === 1 ? "" : "s") + " with facts waiting)"));
          bd.appendChild(el("p", "hint", "If you know a document is right, you can confirm every fact we took from it in one step. Facts in a contradiction, and facts our own check found a problem with, are left for you to look at one by one."));
          var msg = el("p", "note", ""); bd.appendChild(msg);
          docs.slice(0, 60).forEach(function (d) {
            var row = el("div", "bdrow"), t = el("div", "bdt"), acts = el("div", "bdacts");
            if (d.url) { var a = el("a", "hlink", d.title); a.href = d.url; a.target = "_blank"; a.rel = "noopener noreferrer"; t.appendChild(a); } else t.appendChild(el("b", null, d.title));
            t.appendChild(el("span", "hint", " " + d.waiting + " waiting" + (d.held_back ? ", " + d.held_back + " held back by our check" : "")));
            var b = el("button", "btn small ghost", "Confirm all " + d.waiting); b.type = "button"; b.disabled = !canVerify();
            b.addEventListener("click", function () {
              if (needWord()) return;
              if (b.dataset.sure !== "1") { b.dataset.sure = "1"; b.className = "btn small"; b.textContent = "Yes, confirm " + d.waiting + " facts as true"; setTimeout(function () { if (b.isConnected && !b.disabled) { b.dataset.sure = ""; b.className = "btn small ghost"; b.textContent = "Confirm all " + d.waiting; } }, 8000); return; }
              b.disabled = true;
              authed(function (tk) { return call("/rest/v1/rpc/confirm_document", { method: "POST", body: { p_document: d.document_id, p_on_word_of: word() } }, tk); }).then(function (x) {
                if (!x.ok) { b.disabled = false; msg.textContent = fail(x, "That could not be done."); return; }
                var v = x.data || {}; msg.textContent = v.verified + " confirmed from " + d.title + "." + (v.need_another_person ? " " + v.need_another_person + " need a second person." : "") + (v.held_back ? " " + v.held_back + " left for you to look at." : "");
                byDocument(); load(true);
              });
            });
            acts.appendChild(b); row.appendChild(t); row.appendChild(acts); bd.appendChild(row);
          });
        }).catch(function () { bd.hidden = true; });
      }
      if (!verified) { bd.hidden = true; pane.appendChild(bd); byDocument(); }
      var tools = el("div", "tools"), prod = document.createElement("select"), kind = document.createElement("select"), find = document.createElement("input"), list = el("div", "facts"), foot = el("div", "foot"), more = el("button", "btn small", "Show more"), shown = 0, total = 0;
      function opt(sel, label, value) { var o = el("option", null, label); o.value = value; sel.appendChild(o); }
      prod.setAttribute("aria-label", "What the fact is about"); opt(prod, "Everything", "");
      kind.setAttribute("aria-label", "Kind"); opt(kind, verified ? "All" : "All kinds", "");
      if (verified) { opt(kind, "Confirmed by a person", "status=eq.verified"); opt(kind, "Accepted from a document", "status=eq.accepted&accepted_on=eq.document"); opt(kind, "Accepted from the website only", "status=eq.accepted&accepted_on=eq.website"); }
      else { opt(kind, "Our check found a problem", "check_result=in.(wrong_value,wrong_product,not_stated)"); Object.keys(KIND).forEach(function (k) { opt(kind, KIND[k], "kind=eq." + k); }); opt(kind, "Not yet sorted", "kind=is.null"); }
      if (!verified && route().sub === "check") kind.value = "check_result=in.(wrong_value,wrong_product,not_stated)";
      find.type = "search"; find.placeholder = "Search these facts"; find.setAttribute("aria-label", "Search"); more.type = "button";
      tools.appendChild(prod); tools.appendChild(kind); tools.appendChild(find); pane.appendChild(tools); pane.appendChild(list); foot.appendChild(more); pane.appendChild(foot);
      authed(function (tk) { return Promise.all([call("/rest/v1/rpc/fact_subjects", { method: "POST", body: { t: c.id, p_verified: !!verified } }, tk), call("/rest/v1/member?select=user_id,display_name,email&" + T, null, tk)]); }).then(function (r) {
        var gl = { a_company: "The company", b_sold: "What you sell", c_other: "Other names found in your documents, not reviewed" }, og = {};
        (r[0].data || []).forEach(function (e) { var g = og[e.grp]; if (!g) { g = og[e.grp] = document.createElement("optgroup"); g.label = gl[e.grp] || "Other"; prod.appendChild(g); } opt(g, e.name + " (" + e.n + ")", e.id); });
        (r[1].data || []).forEach(function (p) { names[p.user_id] = p.display_name || p.email; });
      }).catch(function () {});
      function load(reset) {
        if (reset) { shown = 0; list.textContent = ""; }
        var q = "/rest/v1/fact?select=id,statement,status,kind,verified_by,verified_at,accepted_at,accepted_on,internal,agency_confirmed_by,on_word_of,check_result,check_note,entity!fact_tenant_id_entity_id_fkey(name),fact_source(quote,document(title))&" + T
              + "&status=" + (verified ? "in.(verified,accepted)" : "eq.draft") + (prod.value ? "&entity_id=eq." + prod.value : "") + (kind.value ? "&" + kind.value : "");
        var term = find.value.trim().replace(/[*(),%]/g, " "); if (term) q += "&statement=ilike.*" + encodeURIComponent(term) + "*";
        q += "&order=" + (verified ? "verified_at.desc.nullslast,entity_id,id" : "entity_id,attribute,id") + "&limit=25&offset=" + shown;
        more.disabled = true;
        authed(function (tk) { return call(q, { prefer: "count=exact" }, tk); }).then(function (r) {
          if (!r.ok) { more.disabled = false; more.hidden = true; if (reset) list.appendChild(el("p", "ckflag bad", fail(r, "These facts could not be loaded. Tell us through Help."))); return; }
          var rows = r.data || []; total = Number(r.range.split("/")[1]) || 0;
          if (reset && !rows.length) list.appendChild(el("p", "empty", verified ? "Nothing here yet." : "Nothing here needs a person."));
          rows.forEach(row); shown += rows.length; more.disabled = false; more.hidden = shown >= total;
        }).catch(function () { more.disabled = false; });
      }
      function day(t) { return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); }
      function row(f) {
        var d = el("div", "fact"), body = el("div"), act = el("div", "acts"), msg = el("span", "note");
        body.appendChild(el("p", "stmt", f.statement)); body.appendChild(el("span", "ent", f.entity ? f.entity.name : ""));
        if (f.kind) body.appendChild(el("span", "ent kind", KIND[f.kind]));
        var CK = { wrong_value: "Our check: this does not match the document", wrong_product: "Our check: the document gives this for a different product", not_stated: "Our check: the document does not say this", relabelled: "Our check moved this to the right measure", unclear: "Our check could not tell from the passage" };
        if (CK[f.check_result] && (f.status === "draft" || f.check_result !== "unclear")) { var ck = el("p", "ckflag" + (f.status === "draft" && f.check_result !== "relabelled" && f.check_result !== "unclear" ? " bad" : ""), CK[f.check_result] + (f.check_note ? ". " + f.check_note : "")); body.appendChild(ck); }
        if (f.internal) body.appendChild(el("span", "ent kind int", "Internal: from an uploaded document"));
        sources(f, body);
        if (f.status === "verified") body.appendChild(el("span", "by", f.verified_by ? "Confirmed by " + (names[f.verified_by] || "a colleague") + ", " + day(f.verified_at) : "Confirmed by the agency on the word of " + f.on_word_of + ", " + day(f.verified_at)));
        if (f.status === "accepted") body.appendChild(el("span", "by" + (f.accepted_on === "website" ? " web" : ""), (f.accepted_on === "website" ? "Accepted from the website only, no manufacturer document found" : "Accepted from its source") + (f.accepted_at ? ", " + day(f.accepted_at) : "")));
        function finish(label) { d.textContent = ""; d.classList.add("done"); d.appendChild(el("span", "note", label)); total -= 1; shown -= 1; counts(); }
        function bad(x, fallback) { msg.textContent = fail(x, fallback); msg.className = "note bad"; }
        function rpc(fn, args, after) {
          d.classList.add("busy");
          authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }).then(function (x) { d.classList.remove("busy"); if (x.ok) after(x.data); else bad(x, "That change was not allowed"); }).catch(function () { d.classList.remove("busy"); });
        }
        function button(label, cls, fn) { var b = el("button", cls, label); b.type = "button"; b.addEventListener("click", fn); act.appendChild(b); }
        function confirmIt() {
          if (needWord()) { msg.textContent = "Say on whose word, at the top of the page."; msg.className = "note bad"; return; }
          rpc("confirm_fact", { p_fact: f.id, p_on_word_of: word() }, function (res) { if (res === "verified") finish(verified ? "Confirmed." : "Verified."); else { msg.textContent = fail({ data: { message: res } }, ""); msg.className = "note"; } });
        }
        function wrong() {
          d.classList.add("busy");
          authed(function (tk) { return call("/rest/v1/fact?id=eq." + f.id, { method: "PATCH", body: { status: "retired" }, prefer: "return=representation" }, tk); }).then(function (x) { d.classList.remove("busy"); if (x.ok && x.data && x.data.length) finish("Set aside."); else bad(x, "That change was not allowed"); }).catch(function () { d.classList.remove("busy"); });
        }
        if (f.status !== "verified" && canVerify()) button(f.status === "accepted" ? "Confirm" : "Correct", f.status === "accepted" ? "linkish" : "btn small", confirmIt);
        if (f.status !== "verified" && (canVerify() || manage)) button("Wrong", "linkish", wrong);
        if (f.status === "verified" && canVerify()) button("Undo", "linkish", function () { rpc("unconfirm_fact", { p_fact: f.id }, function () { finish("Moved back to unverified."); }); });
        act.appendChild(msg); d.appendChild(body); d.appendChild(act); list.appendChild(d);
      }
      var timer; find.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { load(true); }, 350); });
      prod.addEventListener("change", function () { load(true); }); kind.addEventListener("change", function () { load(true); }); more.addEventListener("click", function () { load(false); });
      load(true);
    }

    // ---- Sources: where the company's knowledge comes from, how each is read, and how far reading has got.
    function sourcesPage() {
      var nf = function (n) { return Number(n || 0).toLocaleString("en-GB"); };
      var day = function (t) { return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); };
      pane.appendChild(el("p", "lead", "Where " + c.name + "'s knowledge comes from. Each source is read into documents, and each document is then analysed for facts."));
      var grid = el("div", "srcgrid"); pane.appendChild(grid);
      var TYPES = [["website_pages", "Website pages"], ["website_documents", "Documents on the website"], ["supplied_documents", "Documents supplied"], ["notes", "Notes and calls"],
                   ["uploads", "Uploads"], ["youtube", "YouTube"], ["drives", "Connected drives"]];
      var web = el("div", "panel"), yt = el("div", "panel"), dr = el("div", "panel"), up = el("div", "panel");
      [web, up, yt, dr].forEach(function (x) { pane.appendChild(x); });
      if (!manage) notice("You can see the sources. Ask your admin to change them.");

      function card(name, st, off) {
        var d = el("div", "srccard" + (st ? "" : " off"));
        d.appendChild(el("span", "eyebrow2", name));
        if (!st) { d.appendChild(el("b", "big", "0")); d.appendChild(el("span", "sub", off)); return d; }
        var pct = st.documents ? Math.round(100 * st.analysed / st.documents) : 0, all = st.analysed >= st.documents;
        d.appendChild(el("b", "big", nf(st.documents))); d.appendChild(el("span", "sub", "read"));
        var bar = el("div", "bar"), fill = el("i"); fill.style.width = pct + "%"; bar.appendChild(fill); bar.setAttribute("role", "progressbar"); bar.setAttribute("aria-valuenow", pct); bar.setAttribute("aria-valuemin", 0); bar.setAttribute("aria-valuemax", 100); bar.setAttribute("aria-label", name + " analysed"); d.appendChild(bar);
        d.appendChild(el("span", "sub", all ? "All analysed" : "Analysing: " + nf(st.analysed) + " of " + nf(st.documents)));
        d.appendChild(el("span", "sub", nf(st.facts) + " facts found")); if (st.last_read) d.appendChild(el("span", "sub dim", "Last read " + day(st.last_read)));
        return d;
      }
      function load() {
        authed(function (tk) { return Promise.all([call("/rest/v1/rpc/source_status", { method: "POST", body: { p_tenant: c.id } }, tk), call("/rest/v1/source?select=id,kind,config,last_run_at,last_problems&" + T + "&order=created_at", null, tk)]); }).then(function (r) {
          var by = {}, src = Array.isArray(r[1].data) ? r[1].data : []; if (!r[0].ok || !Array.isArray(r[0].data)) grid.before(el("p", "note bad", "The reading status could not be loaded just now. The settings below still work.")); else r[0].data.forEach(function (x) { by[x.kind] = x; });
          var chans = src.filter(function (x) { return x.kind === "youtube"; });
          grid.textContent = "";
          TYPES.forEach(function (t) {
            var off = t[0] === "youtube" ? (chans.length ? chans.length + (chans.length === 1 ? " channel" : " channels") + " saved, nothing read yet" : "Not connected") : t[0] === "drives" ? "Not available yet" : "Nothing read yet";
            grid.appendChild(card(t[1], by[t[0]], off));
          });
          website(src.filter(function (x) { return x.kind === "website"; })[0]); youtube(chans);
        }).catch(function () { grid.textContent = ""; grid.appendChild(el("p", "empty", "The sources could not be loaded.")); });
      }
      function save(row, body, msg, after) {
        msg.className = "note"; msg.textContent = "Saving…";
        authed(function (tk) { return row ? call("/rest/v1/source?id=eq." + row.id, { method: "PATCH", body: body, prefer: "return=representation" }, tk) : call("/rest/v1/source", { method: "POST", body: Object.assign({ tenant_id: c.id }, body), prefer: "return=representation" }, tk); })
          .then(function (x) { if (!x.ok || !x.data || !x.data.length) throw x; after(x.data[0]); }).catch(function (x) { msg.textContent = fail(x, "That could not be saved. Check the address."); msg.className = "note bad"; });
      }
      function field(into, label, input) { var l = el("label", "fld", label); l.appendChild(input); into.appendChild(l); return input; }
      function tick(into, label, on, hint) { var l = el("label", "tick"), i = document.createElement("input"), t = el("span"); i.type = "checkbox"; i.checked = on; i.disabled = !manage; t.appendChild(document.createTextNode(label)); if (hint) t.appendChild(el("small", null, hint)); l.appendChild(i); l.appendChild(t); into.appendChild(l); return i; }
      function website(row) {
        var cfg = (row && row.config) || {}, msg = el("p", "note"), dom = document.createElement("input"), extra = document.createElement("textarea");
        web.textContent = ""; web.appendChild(el("h2", null, "Website")); web.appendChild(el("p", null, "The site we read, and how we read it."));
        dom.type = "text"; dom.placeholder = "example.com"; dom.value = cfg.domain || ""; dom.disabled = !manage; field(web, "Domain", dom);
        var robots = tick(web, "Respect robots.txt", cfg.respect_robots !== false, "Leave this on unless pages you want read are blocked to crawlers on purpose. It is your site, so turning it off is your call.");
        var subs = tick(web, "Include subdomains", !!cfg.include_subdomains, "Also read shop.example.com, support.example.com and the like, where the sitemaps name them.");
        extra.rows = 3; extra.placeholder = "One domain per line"; extra.value = (cfg.extra_domains || []).join("\n"); extra.disabled = !manage; field(web, "Secondary domains", extra);
        if (row && row.last_run_at) web.appendChild(el("p", "hint", "Last read " + day(row.last_run_at) + (row.last_problems && row.last_problems.length ? ". " + row.last_problems.length + " problems recorded, the first: " + row.last_problems[0] : ", no problems recorded.")));
        if (!manage) return;
        var b = el("button", "btn", row ? "Save" : "Add website"); b.type = "button"; web.appendChild(b); web.appendChild(msg);
        b.addEventListener("click", function () {
          var clean = function (v) { return v.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/\/.*$/, ""); };
          var d = clean(dom.value), ex = extra.value.split(/[\n,]+/).map(clean).filter(Boolean), ok = /^[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$/;
          if (!ok.test(d) || ex.some(function (x) { return !ok.test(x); })) { msg.textContent = "Give each domain as example.com, without https or a path."; msg.className = "note bad"; return; }
          save(row, { kind: "website", config: Object.assign({}, cfg, { domain: d, respect_robots: robots.checked, include_subdomains: subs.checked, extra_domains: ex }) }, msg, function (saved) { website(saved); web.appendChild(el("p", "note", "Saved. The new settings apply the next time the website is read.")); });
        });
      }
      function uploads() {
        var isAdmin = !!m && m.is_admin, list = el("div", "uplist"), msg = el("p", "note"), timer = null;
        var LABEL = { received: "Waiting to be read", released: "Released, waiting to be read", read: "Read, waiting to be analysed", analysed: "Analysed", failed: "Not read", held: "Held for a decision" };
        up.appendChild(el("h2", null, "Uploads")); up.appendChild(el("p", null, "Documents sent to us directly: PDFs, Word documents and text files that are not on the website. Up to 40 MB each."));
        up.appendChild(el("p", "hint", "Every file is checked on our own machine before any of it is analysed. One that looks financial, or about customers or staff, is held and its text discarded until an admin at " + c.name + " decides. Facts drawn only from uploads are kept internal."));
        if (manage) {
          var drop = el("label", "drop"), inp = document.createElement("input"); inp.type = "file"; inp.multiple = true; inp.accept = ".pdf,.docx,.txt,.md,.csv";
          drop.appendChild(inp); drop.appendChild(el("b", null, "Choose files")); drop.appendChild(el("span", null, " or drop them here")); up.appendChild(drop); up.appendChild(msg);
          inp.addEventListener("change", function () { send(Array.prototype.slice.call(inp.files)); inp.value = ""; });
          ["dragenter", "dragover"].forEach(function (e) { drop.addEventListener(e, function (ev) { ev.preventDefault(); drop.classList.add("over"); }); });
          ["dragleave", "drop"].forEach(function (e) { drop.addEventListener(e, function (ev) { ev.preventDefault(); drop.classList.remove("over"); }); });
          drop.addEventListener("drop", function (ev) { send(Array.prototype.slice.call(ev.dataTransfer.files)); });
        }
        up.appendChild(list);
        function send(files) {
          var bad = [], done = 0, queue = files.filter(function (f) {
            if (!/\.(pdf|docx|txt|md|csv)$/i.test(f.name)) { bad.push(f.name + ": not a PDF, Word document or text file"); return false; }
            if (f.size > 41943040) { bad.push(f.name + ": over 40 MB"); return false; }
            if (!f.size) { bad.push(f.name + ": empty"); return false; }
            return true;
          });
          function next() {
            if (!queue.length) { msg.className = bad.length ? "note bad" : "note"; msg.textContent = (done ? done + (done === 1 ? " file" : " files") + " received. " : "") + bad.join(". "); refresh(); return; }
            var f = queue.shift(), id = crypto.randomUUID(), path = c.id + "/" + id + "/" + (f.name.replace(/[^A-Za-z0-9._-]+/g, "_").slice(-80) || "file");
            msg.className = "note"; msg.textContent = "Sending " + f.name + "…";
            authed(function (tk) {
              return fetch(SUPA + "/storage/v1/object/uploads/" + path, { method: "POST", headers: { apikey: KEY, authorization: "Bearer " + tk, "content-type": f.type || "application/octet-stream" }, body: f }).then(function (r) {
                if (!r.ok) throw new Error("store");
                return call("/rest/v1/upload", { method: "POST", body: { id: id, tenant_id: c.id, name: f.name.slice(0, 200), storage_path: path, bytes: f.size } }, tk);
              });
            }).then(function (x) { if (x.ok) done += 1; else bad.push(f.name + ": could not be recorded"); next(); }).catch(function () { bad.push(f.name + ": could not be sent"); next(); });
          }
          next();
        }
        function act(row, fn, args) { row.classList.add("busy"); authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }).then(function (x) { if (!x.ok) { row.classList.remove("busy"); msg.textContent = fail(x, "That was not allowed"); msg.className = "note bad"; } else refresh(); }).catch(function () { row.classList.remove("busy"); }); }
        function refresh() {
          clearTimeout(timer);
          if (!list.isConnected) return;
          authed(function (tk) { return call("/rest/v1/upload?select=id,name,bytes,status,reason,created_at&" + T + "&status=neq.removed&order=created_at.desc&limit=200", null, tk); }).then(function (r) {
            var rows = Array.isArray(r.data) ? r.data : []; list.textContent = "";
            rows.forEach(function (u) {
              var row = el("div", "conn up-" + u.status), t = el("div"); t.appendChild(el("b", null, u.name));
              t.appendChild(el("small", null, (u.bytes > 1048576 ? (u.bytes / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(u.bytes / 1024)) + " KB") + " · " + new Date(u.created_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" })
                + (u.status === "held" ? " · Held because " + u.reason + ". Its text has not been kept." : u.status === "failed" ? " · " + u.reason.charAt(0).toUpperCase() + u.reason.slice(1) + "." : "")));
              row.appendChild(t); row.appendChild(el("span", "chip " + u.status, LABEL[u.status] || u.status));
              function button(label, cls, fn) { var b = el("button", cls, label); b.type = "button"; b.addEventListener("click", fn); row.appendChild(b); }
              if (u.status === "held" && isAdmin) { button("Read it anyway", "btn small", function () { act(row, "decide_upload", { p_upload: u.id, p_read: true }); }); button("Never read", "linkish", function () { act(row, "decide_upload", { p_upload: u.id, p_read: false }); }); }
              else if (u.status === "held") row.appendChild(el("span", "soon", "An admin at " + c.name + " decides"));
              else if (manage) button("Remove", "linkish", function () { act(row, "remove_upload", { p_upload: u.id }); });
              list.appendChild(row);
            });
            if (rows.some(function (u) { return u.status === "received" || u.status === "released" || u.status === "read"; })) timer = setTimeout(function () { refresh(); load(); }, 20000);
          }).catch(function () {});
        }
        refresh();
      }
      function connector(into, name, what, verb) {
        var r = el("div", "conn"), t = el("div"); t.appendChild(el("b", null, name)); t.appendChild(el("small", null, what)); r.appendChild(t);
        var b = el("button", "btn small ghost", verb || "Connect"); b.type = "button"; b.disabled = true; b.title = "Not available yet"; r.appendChild(b); r.appendChild(el("span", "soon", "Not available yet")); into.appendChild(r);
      }
      function youtube(chans) {
        var msg = el("p", "note"), url = document.createElement("input");
        yt.textContent = ""; yt.setAttribute("data-vc", "youtube"); yt.appendChild(el("h2", null, "YouTube"));
        yt.appendChild(el("p", null, "Your channel's videos, read from their captions. The channel's owner signs in with Google and gives permission. We read the list of your public videos and their captions, and nothing else."));
        var rows = el("div"); yt.appendChild(rows);
        authed(function (tk) { return call("/rest/v1/rpc/youtube_status", { method: "POST", body: { p_tenant: c.id } }, tk); }).then(function (sr) {
          var st = {}; (sr.ok && Array.isArray(sr.data) ? sr.data : []).forEach(function (x) { st[x.source] = x; });
          chans.forEach(function (ch) {
            var x = st[ch.id] || {}, r = el("div", "conn"), t = el("div"), name = ch.config.channel_url.replace(/^https:\/\/(www\.)?/, "");
            t.appendChild(el("b", null, x.connected && x.channel_title ? x.channel_title + " (" + name + ")" : name));
            var line = !x.connected ? "Saved. Not connected, so nothing is read."
              : x.read + " of " + x.videos + (x.videos === 1 ? " video" : " videos") + " read" + (x.waiting ? ", " + x.waiting + " waiting" : "") + (x.no_captions ? ", " + x.no_captions + " with no captions" : "") + (x.not_public ? ", " + x.not_public + " private or unlisted and not read" : "") + (x.held ? ", " + x.held + " held" : "") + (x.other ? ", " + x.other + " could not be read" : "") + ".";
            t.appendChild(el("small", null, line));
            if (x.connected && x.made_by_youtube) t.appendChild(el("small", null, x.made_by_youtube + (x.made_by_youtube === 1 ? " transcript was" : " transcripts were") + " made by YouTube from the sound, not written by a person. They can mishear names and figures."));
            if (x.connected && x.waiting && x.day_used_up) t.appendChild(el("small", null, "Today's allowance from Google is used. The rest are read from tomorrow."));
            if (x.problem) t.appendChild(el("small", "bad", x.problem));
            r.appendChild(t);
            if (manage) {
              var acts = el("div");
              if (!x.connected || x.problem) {
                var cb = el("button", "btn", x.problem ? "Connect again" : "Connect with Google"); cb.type = "button"; cb.setAttribute("data-vc", "youtube-connect");
                if (x.can_connect === false) { cb.disabled = true; cb.title = "Not available yet"; }
                cb.addEventListener("click", function () { cb.disabled = true;
                  authed(function (tk) { return call("/rest/v1/rpc/youtube_connect_begin", { method: "POST", body: { p_source: ch.id } }, tk); }).then(function (b) {
                    if (b.ok && /^[0-9a-f]{64}$/.test(b.data || "")) { location.assign("/connect/youtube/go/" + b.data); return; }
                    cb.disabled = false; msg.textContent = fail(b, "That could not be started. Please try again."); msg.className = "note bad"; }); });
                acts.appendChild(cb);
              }
              if (x.connected) { var db = el("button", "linkish", "Disconnect"); db.type = "button"; db.addEventListener("click", function () { authed(function (tk) { return call("/rest/v1/rpc/youtube_disconnect", { method: "POST", body: { p_source: ch.id } }, tk); }).then(load); }); acts.appendChild(db); }
              else { var xb = el("button", "linkish", "Remove"); xb.type = "button"; xb.addEventListener("click", function () { authed(function (tk) { return call("/rest/v1/source?id=eq." + ch.id, { method: "DELETE" }, tk); }).then(load); }); acts.appendChild(xb); }
              r.appendChild(acts);
            }
            rows.appendChild(r);
          });
          if (chans.length && manage) rows.appendChild(el("p", "hint", "Google's page will say VeroContext can see, edit and delete your videos and captions. That is the only permission Google offers for reading captions. We only read: we change and delete nothing. Private and unlisted videos are never read. Disconnect at any time and we give the permission back."));
        });
        if (!manage) return;
        url.type = "url"; url.placeholder = "https://www.youtube.com/@yourchannel"; field(yt, "Channel address", url);
        var b = el("button", "btn", "Add channel"); b.type = "button"; yt.appendChild(b); yt.appendChild(msg);
        b.addEventListener("click", function () {
          var v = url.value.trim().replace(/^http:/, "https:").replace(/\/(videos|featured|about)?\/?$/, "");
          if (!/^https:\/\/(www\.)?youtube\.com\/(@[\w.-]+|channel\/[\w-]+|user\/[\w.-]+)$/.test(v)) { msg.textContent = "Give the channel's address, such as https://www.youtube.com/@yourchannel"; msg.className = "note bad"; return; }
          save(null, { kind: "youtube", config: { channel_url: v } }, msg, load);
        });
      }
      dr.appendChild(el("h2", null, "Connected drives")); dr.appendChild(el("p", null, "Folders of documents kept in cloud storage. Only folders you point us at are read, and nothing in them is changed."));
      connector(dr, "Google Drive", "Brochures, manuals and specifications kept in Drive."); connector(dr, "Microsoft OneDrive", "Including SharePoint document libraries."); connector(dr, "Dropbox", "Shared folders of product documents.");
      uploads();
      load();
    }

    // ---- Documents: everything in the knowledge base, and pairs that look like an old and a new version.
    function documentsPage() {
      var review = !!m ? (m.is_admin || m.can_verify) : (agency && c.agency_may_confirm);
      var dt = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : ""; };
      var nf = function (n) { return Number(n || 0).toLocaleString("en-GB"); };
      var subs = el("div", "subtabs"), allBox = el("div"), vers = el("div"), msg = el("p", "note"), tabAll = el("button", "subtab", "All documents"), tabVer = el("button", "subtab", "Possible new versions"), verN = el("span", "count", "");
      tabAll.type = tabVer.type = "button"; tabVer.appendChild(verN); subs.setAttribute("role", "tablist"); subs.appendChild(tabAll); subs.appendChild(tabVer); pane.appendChild(subs); pane.appendChild(allBox); pane.appendChild(vers);
      function show(which, quiet) { var v = which === "versions"; tabAll.classList.toggle("on", !v); tabVer.classList.toggle("on", v); tabAll.setAttribute("aria-selected", !v); tabVer.setAttribute("aria-selected", v); allBox.hidden = v; vers.hidden = !v; if (!quiet) setRoute("documents", v ? "versions" : ""); }
      tabAll.addEventListener("click", function () { show("all"); }); tabVer.addEventListener("click", function () { show("versions"); });
      var pane0 = pane; pane = allBox;                          // the list builds into its own tab
      var tools = el("div", "tools"), type = document.createElement("select"), find = document.createElement("input"), old = el("label", "tick inline"), oldBox = document.createElement("input");
      [["", "All types"], ["Web page", "Web pages"], ["PDF", "PDFs"], ["Word document", "Word documents"], ["Text file", "Text files"], ["Video transcript", "Video transcripts"], ["Call notes", "Call notes"], ["Review notes", "Review notes"]].forEach(function (o) { var x = el("option", null, o[1]); x.value = o[0]; type.appendChild(x); });
      type.setAttribute("aria-label", "Type"); find.type = "search"; find.placeholder = "Search by name or address"; find.setAttribute("aria-label", "Search");
      oldBox.type = "checkbox"; old.appendChild(oldBox); old.appendChild(document.createTextNode("Show retired"));
      tools.appendChild(type); tools.appendChild(find); tools.appendChild(old); pane.appendChild(tools); pane.appendChild(msg);
      var wrap = el("div", "tablewrap"), table = el("table", "docs"), body = document.createElement("tbody"), foot = el("div", "foot"), more = el("button", "btn small", "Show more"), info = el("span", "hint"), shown = 0, seq = 0;
      var head = document.createElement("thead"), hr = document.createElement("tr"); ["Document", "Type", "From", "Document date", "Read", "Facts", "Products"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); head.appendChild(hr);
      table.appendChild(head); table.appendChild(body); wrap.appendChild(table); pane.appendChild(wrap); more.type = "button"; foot.appendChild(more); foot.appendChild(info); pane.appendChild(foot);
      pane = pane0; show(route().sub === "versions" ? "versions" : "all", true);
      function rpc(fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); }
      // The text we hold for a document, in a reading panel. For a document with no web address this is the only copy to look at.
      function viewText(id, title) {
        var dlg = document.createElement("dialog"), bar = el("div", "dlg-bar"), x = el("button", "linkish", "Close"), pre = el("pre", "doctext", "Loading…"); dlg.className = "reader";
        x.type = "button"; x.addEventListener("click", function () { dlg.close(); }); dlg.addEventListener("close", function () { dlg.remove(); }); dlg.addEventListener("click", function (e) { if (e.target === dlg) dlg.close(); });
        bar.appendChild(el("b", null, title)); bar.appendChild(x); dlg.appendChild(bar); dlg.appendChild(el("p", "hint", "This is the text we read from the document, which is what facts are drawn from. Layout, tables and pictures are not kept.")); dlg.appendChild(pre);
        document.body.appendChild(dlg); dlg.showModal();
        authed(function (tk) { return call("/rest/v1/document?select=body&id=eq." + id, null, tk); }).then(function (r) { pre.textContent = r.ok && r.data && r.data[0] && r.data[0].body ? r.data[0].body : "The text could not be loaded."; }).catch(function () { pre.textContent = "The text could not be loaded."; });
      }
      function links(into, id, title, url) {
        var w = el("span", "doclinks");
        if (url) { var a = el("a", null, "Open the original"); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; w.appendChild(a); }
        var b = el("button", "textlink", "View the text we hold"); b.type = "button"; b.addEventListener("click", function () { viewText(id, title); }); w.appendChild(b); into.appendChild(w);
      }
      function load(reset) {
        if (reset) { shown = 0; body.textContent = ""; }
        more.disabled = true; var mine = ++seq;                 // a newer request makes an older answer stale
        rpc("document_list", { p_tenant: c.id, p_type: type.value || null, p_search: find.value.trim() || null, p_retired: oldBox.checked, p_limit: 50, p_offset: shown }).then(function (r) {
          if (mine !== seq) return;
          var rows = Array.isArray(r.data) ? r.data : [], total = rows.length ? Number(rows[0].total) : shown;
          if (!r.ok) { msg.textContent = "The documents could not be loaded just now."; msg.className = "note bad"; }
          if (reset && !rows.length && r.ok) { var tr = document.createElement("tr"), td = el("td", "empty", oldBox.checked ? "No retired documents." : "No documents match."); td.colSpan = 7; tr.appendChild(td); body.appendChild(tr); }
          rows.forEach(function (d) {
            var tr = document.createElement("tr"), name = el("td", "name");
            if (d.url) { var a = el("a", null, d.title); a.href = d.url; a.target = "_blank"; a.rel = "noopener noreferrer"; name.appendChild(a); } else name.appendChild(el("span", null, d.title));
            links(name, d.id, d.title, d.url);
            if (d.gone_at) {
              name.appendChild(el("small", null, "Retired " + dt(d.gone_at) + (d.replaced_by_title ? ", replaced by " + d.replaced_by_title : "")));
              if (review) { var b = el("button", "linkish", "Bring back"); b.type = "button"; b.addEventListener("click", function () { rpc("restore_document", { p_doc: d.id }).then(function (x) { if (x.ok) { load(true); counts(); } else { msg.textContent = fail(x, "That was not allowed"); msg.className = "note bad"; } }); }); name.appendChild(b); }
            }
            tr.appendChild(name); tr.appendChild(el("td", null, d.doc_type || "")); tr.appendChild(el("td", null, d.origin));
            var when = el("td"); if (d.source_modified_at) { when.appendChild(el("span", null, dt(d.source_modified_at))); if (d.source_created_at && dt(d.source_created_at) !== dt(d.source_modified_at)) when.appendChild(el("small", null, "created " + dt(d.source_created_at))); } else when.appendChild(el("span", "dim", "Not known"));
            tr.appendChild(when); var rd = el("td"); rd.appendChild(el("span", null, dt(d.read_at))); if (!d.analysed_at && !d.gone_at) rd.appendChild(el("small", null, "not analysed yet")); tr.appendChild(rd);
            tr.appendChild(el("td", "num", nf(d.facts))); tr.appendChild(el("td", "prod", (d.products || []).join(", ")));
            body.appendChild(tr);
          });
          shown += rows.length; more.disabled = false; more.hidden = shown >= total; info.textContent = r.ok ? nf(shown) + " of " + nf(total) : "";
        }).catch(function () { more.disabled = false; });
      }
      function versions() {
        rpc("version_pairs", { p_tenant: c.id }).then(function (r) {
          var rows = Array.isArray(r.data) ? r.data : []; vers.textContent = ""; verN.textContent = rows.length ? rows.length : "";
          if (!rows.length) { vers.appendChild(el("p", "empty", "Nothing to review. When a document arrives that looks like a newer version of one we hold, the pair appears here.")); return; }
          vers.appendChild(el("p", "lead", "These look like an older and a newer version of the same document. Retiring the older one takes it out of the knowledge base, along with any unconfirmed fact that rests only on it. Its text is kept, so it can be brought back." + (review ? "" : " You can see these. Someone who can verify facts decides.")));
          rows.forEach(function (v) {
            var card = el("div", "conflict"), pair = el("div", "pair"), note = el("span", "note");
            function side(label, title, type, date, read, facts, extra, id, url) { var d = el("div", "side"); d.appendChild(el("span", "tag wide", label)); d.appendChild(el("p", "stmt", title)); links(d, id, title, url); d.appendChild(el("span", "doc", type + (date ? " · dated " + dt(date) : " · date not known") + " · read " + dt(read))); d.appendChild(el("span", "doc", nf(facts) + " facts" + (extra || ""))); return d; }
            pair.appendChild(side("Older", v.older_title, v.older_type, v.older_date, v.older_read, v.older_facts, Number(v.older_only) ? ", " + nf(v.older_only) + " resting only on this one" : "", v.older_id, v.older_url));
            pair.appendChild(side("Newer", v.newer_title, v.newer_type, v.newer_date, v.newer_read, v.newer_facts, "", v.newer_id, v.newer_url));
            card.appendChild(el("p", "why", v.why)); card.appendChild(pair);
            if (review) {
              var o = el("div", "other"), a = el("button", "btn small", "Retire the older one"), b = el("button", "linkish", "They are different documents"); a.type = b.type = "button";
              function decide(retire) { card.classList.add("busy"); rpc("decide_version", { p_pair: v.id, p_retire: retire }).then(function (x) { card.classList.remove("busy"); if (!x.ok) { note.textContent = fail(x, "That was not allowed"); note.className = "note bad"; return; } card.textContent = ""; card.classList.add("done"); card.appendChild(el("p", "note", retire ? "Retired. " + nf(x.data) + " facts that rested only on it were retired with it." : "Kept as two documents.")); counts(); load(true); if (retire) setTimeout(versions, 1200); }).catch(function () { card.classList.remove("busy"); }); }
              a.addEventListener("click", function () { decide(true); }); b.addEventListener("click", function () { decide(false); }); o.appendChild(a); o.appendChild(b); o.appendChild(note); card.appendChild(o);
            }
            vers.appendChild(card);
          });
        }).catch(function () {});
      }
      var timer; find.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { load(true); }, 350); });
      type.addEventListener("change", function () { load(true); }); oldBox.addEventListener("change", function () { load(true); }); more.addEventListener("click", function () { load(false); });
      versions(); load(true);
    }

    // ---- Context layer: llms.txt, llm-info and a fact page for each product. Written as Markdown by tools/context.py,
    // shown here as a plain document, and downloadable as Markdown, Word or HTML. Everything is built in the browser.
    function mdInline(t) {                                    // -> runs of { text, bold, href }
      var out = [], re = /\*\*\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)\*\*|\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|\*\*([^*]+)\*\*/g, last = 0, m;
      while ((m = re.exec(t))) { if (m.index > last) out.push({ text: t.slice(last, m.index) }); if (m[1]) out.push({ text: m[1], href: m[2], bold: true }); else if (m[3]) out.push({ text: m[3], href: m[4] }); else out.push({ text: m[5], bold: true }); last = re.lastIndex; }
      if (last < t.length) out.push({ text: t.slice(last) }); return out;
    }
    function mdBlocks(md) {
      var B = [], lines = md.split("\n"), i = 0, m;
      while (i < lines.length) {
        var l = lines[i];
        if (!l.trim()) { i++; continue; }
        if ((m = /^(#{1,3}) (.*)$/.exec(l))) { B.push({ t: "h", l: m[1].length, runs: mdInline(m[2]) }); i++; }
        else if (/^> /.test(l)) { B.push({ t: "q", runs: mdInline(l.slice(2)) }); i++; }
        else if (/^- /.test(l)) { var it = []; while (i < lines.length && /^- /.test(lines[i])) { it.push(mdInline(lines[i].slice(2))); i++; } B.push({ t: "ul", items: it }); }
        else if (/^\|/.test(l)) { var rows = []; while (i < lines.length && /^\|/.test(lines[i])) { if (!/^\|[\s|:-]+\|$/.test(lines[i])) rows.push(lines[i].replace(/^\||\|$/g, "").split("|").map(function (x) { return mdInline(x.trim()); })); i++; } B.push({ t: "table", head: rows[0] || [], rows: rows.slice(1) }); }
        else { B.push({ t: "p", runs: mdInline(l) }); i++; }
      }
      return B;
    }
    function mdDom(B) {
      var root = el("div", "paper");
      function runs(into, rs) { rs.forEach(function (r) { var n = r.href ? el("a", null, r.text) : r.bold ? el("strong", null, r.text) : document.createTextNode(r.text); if (r.href) { n.href = r.href; n.target = "_blank"; n.rel = "noopener noreferrer"; if (r.bold) n.style.fontWeight = "600"; } into.appendChild(n); }); return into; }
      B.forEach(function (b) {
        if (b.t === "h") root.appendChild(runs(el("h" + b.l), b.runs)); else if (b.t === "q") root.appendChild(runs(el("blockquote"), b.runs)); else if (b.t === "p") root.appendChild(runs(el("p"), b.runs));
        else if (b.t === "ul") { var ul = el("ul"); b.items.forEach(function (x) { ul.appendChild(runs(el("li"), x)); }); root.appendChild(ul); }
        else { var w = el("div", "tablewrap2"), tb = el("table"), th = el("thead"), tr = el("tr"), bd = el("tbody"); b.head.forEach(function (c2) { tr.appendChild(runs(el("th"), c2)); }); th.appendChild(tr); tb.appendChild(th); b.rows.forEach(function (r) { var x = el("tr"); r.forEach(function (c2) { x.appendChild(runs(el("td"), c2)); }); bd.appendChild(x); }); tb.appendChild(bd); w.appendChild(tb); root.appendChild(w); }
      });
      return root;
    }
    function esc(t) { return String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
    function mdHtml(B, title) {
      function runs(rs) { return rs.map(function (r) { var t = esc(r.text); if (r.bold) t = "<strong>" + t + "</strong>"; return r.href ? '<a href="' + esc(r.href) + '">' + t + "</a>" : t; }).join(""); }
      var body = B.map(function (b) {
        if (b.t === "h") return "<h" + b.l + ">" + runs(b.runs) + "</h" + b.l + ">"; if (b.t === "q") return "<blockquote>" + runs(b.runs) + "</blockquote>"; if (b.t === "p") return "<p>" + runs(b.runs) + "</p>";
        if (b.t === "ul") return "<ul>\n" + b.items.map(function (x) { return "  <li>" + runs(x) + "</li>"; }).join("\n") + "\n</ul>";
        return "<table>\n<thead><tr>" + b.head.map(function (c2) { return "<th>" + runs(c2) + "</th>"; }).join("") + "</tr></thead>\n<tbody>\n" + b.rows.map(function (r) { return "<tr>" + r.map(function (c2) { return "<td>" + runs(c2) + "</td>"; }).join("") + "</tr>"; }).join("\n") + "\n</tbody>\n</table>";
      }).join("\n");
      return '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>' + esc(title) + "</title>\n<style>\nbody{font:17px/1.65 Georgia,'Times New Roman',serif;color:#1b2733;max-width:760px;margin:40px auto;padding:0 20px}h1,h2,h3{font-family:system-ui,-apple-system,'Segoe UI',Arial,sans-serif;line-height:1.25;color:#102941}h1{font-size:32px}h2{font-size:22px;margin-top:36px;border-bottom:1px solid #dde3ea;padding-bottom:6px}h3{font-size:17px;margin-top:24px}blockquote{margin:16px 0;padding:6px 18px;border-left:4px solid #f2ae30;background:#faf7f0;font-size:19px}table{border-collapse:collapse;width:100%;font:15px/1.5 system-ui,Arial,sans-serif}th,td{border:1px solid #dde3ea;padding:8px 10px;text-align:left;vertical-align:top}th{background:#f1f5f9}a{color:#174c8c}li{margin:6px 0}\n</style>\n</head>\n<body>\n" + body + "\n</body>\n</html>\n";
    }
    // A Word file is a zip of a few XML files. This writes it uncompressed, which Word, Pages and Google Docs all open.
    function mdDocx(B) {
      var links = [], x = function (t) { return esc(t).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, ""); };
      function run(r, extra) { var rp = (r.bold ? "<w:b/>" : "") + (extra || "") + (r.href ? '<w:color w:val="174C8C"/><w:u w:val="single"/>' : ""), w = "<w:r>" + (rp ? "<w:rPr>" + rp + "</w:rPr>" : "") + '<w:t xml:space="preserve">' + x(r.text) + "</w:t></w:r>"; if (!r.href) return w; links.push(r.href); return '<w:hyperlink r:id="rId' + (links.length + 1) + '">' + w + "</w:hyperlink>"; }
      function para(rs, style, lead, extra) { return "<w:p>" + (style ? '<w:pPr><w:pStyle w:val="' + style + '"/></w:pPr>' : "") + (lead ? '<w:r><w:t xml:space="preserve">' + lead + "</w:t></w:r>" : "") + rs.map(function (r) { return run(r, extra); }).join("") + "</w:p>"; }
      var body = B.map(function (b) {
        if (b.t === "h") return para(b.runs, "Heading" + b.l); if (b.t === "q") return para(b.runs, "Quote"); if (b.t === "p") return para(b.runs);
        if (b.t === "ul") return b.items.map(function (it) { return para(it, "Bullet", "\u2022\t"); }).join("");
        var n = Math.max(b.head.length, 1), wd = Math.floor(9000 / n), cellx = function (c2, head) { return '<w:tc><w:tcPr><w:tcW w:w="' + wd + '" w:type="dxa"/>' + (head ? '<w:shd w:val="clear" w:color="auto" w:fill="F1F5F9"/>' : "") + "</w:tcPr>" + para(c2, "Cell", "", head ? "<w:b/>" : "") + "</w:tc>"; };
        return '<w:tbl><w:tblPr><w:tblW w:w="9000" w:type="dxa"/><w:tblBorders>' + ["top", "left", "bottom", "right", "insideH", "insideV"].map(function (e) { return "<w:" + e + ' w:val="single" w:sz="4" w:space="0" w:color="C8D1DB"/>'; }).join("") + "</w:tblBorders></w:tblPr><w:tblGrid>" + b.head.map(function () { return '<w:gridCol w:w="' + wd + '"/>'; }).join("") + "</w:tblGrid><w:tr>" + b.head.map(function (c2) { return cellx(c2, true); }).join("") + "</w:tr>" + b.rows.map(function (r) { return "<w:tr>" + r.map(function (c2) { return cellx(c2, false); }).join("") + "</w:tr>"; }).join("") + "</w:tbl><w:p/>";
      }).join("");
      var NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"', H = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
      function st(id, name, sz, o) { o = o || {}; return '<w:style w:type="paragraph" w:styleId="' + id + '"><w:name w:val="' + name + '"/>' + (id === "Normal" ? "" : '<w:basedOn w:val="Normal"/>') + "<w:pPr>" + (o.keep ? "<w:keepNext/>" : "") + '<w:spacing w:before="' + (o.before || 0) + '" w:after="' + (o.after === undefined ? 140 : o.after) + '"/>' + (o.ind ? '<w:ind w:left="' + o.ind + '"' + (o.hang ? ' w:hanging="' + o.hang + '"' : "") + "/>" : "") + (o.lvl !== undefined ? '<w:outlineLvl w:val="' + o.lvl + '"/>' : "") + "</w:pPr><w:rPr>" + (o.b ? "<w:b/>" : "") + (o.i ? "<w:i/>" : "") + (o.color ? '<w:color w:val="' + o.color + '"/>' : "") + '<w:sz w:val="' + sz + '"/></w:rPr></w:style>'; }
      var files = [
        ["[Content_Types].xml", H + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>'],
        ["_rels/.rels", H + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'],
        ["word/document.xml", H + "<w:document " + NS + "><w:body>" + body + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr></w:body></w:document>'],
        ["word/styles.xml", H + "<w:styles " + NS + '><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault></w:docDefaults>' + st("Normal", "Normal", 22) + st("Heading1", "heading 1", 40, { b: 1, color: "102941", after: 200, keep: 1, lvl: 0 }) + st("Heading2", "heading 2", 28, { b: 1, color: "102941", before: 360, after: 140, keep: 1, lvl: 1 }) + st("Heading3", "heading 3", 24, { b: 1, color: "102941", before: 240, after: 100, keep: 1, lvl: 2 }) + st("Quote", "Quote", 24, { i: 1, ind: 360, after: 200 }) + st("Bullet", "Bullet", 22, { ind: 360, hang: 360, after: 80 }) + st("Cell", "Cell", 20, { after: 0 }) + "</w:styles>"],
        ["word/_rels/document.xml.rels", H + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' + links.map(function (u, i) { return '<Relationship Id="rId' + (i + 2) + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="' + esc(u) + '" TargetMode="External"/>'; }).join("") + "</Relationships>"]
      ];
      var enc = new TextEncoder(), crcT = [], parts = [], central = [], off = 0;
      for (var n = 0; n < 256; n++) { var cc = n; for (var k = 0; k < 8; k++) cc = cc & 1 ? 0xEDB88320 ^ (cc >>> 1) : cc >>> 1; crcT[n] = cc >>> 0; }
      function crc(u) { var c3 = 0xFFFFFFFF; for (var i = 0; i < u.length; i++) c3 = crcT[(c3 ^ u[i]) & 255] ^ (c3 >>> 8); return (c3 ^ 0xFFFFFFFF) >>> 0; }
      function rec(sig, fields) { var a = [sig & 255, sig >>> 8 & 255, sig >>> 16 & 255, sig >>> 24 & 255]; fields.forEach(function (f) { for (var i = 0; i < f[1]; i++) a.push(f[0] >>> (8 * i) & 255); }); return new Uint8Array(a); }
      files.forEach(function (f) {
        var name = enc.encode(f[0]), data = enc.encode(f[1]), c3 = crc(data), common = [[20, 2], [0x0800, 2], [0, 2], [0, 2], [0x21, 2], [c3, 4], [data.length, 4], [data.length, 4], [name.length, 2], [0, 2]];
        parts.push(rec(0x04034b50, common), name, data);
        central.push(rec(0x02014b50, [[20, 2]].concat(common, [[0, 2], [0, 2], [0, 2], [0, 4], [off, 4]])), name); off += 30 + name.length + data.length;
      });
      var csize = central.reduce(function (a, u) { return a + u.length; }, 0);
      return new Blob(parts.concat(central, [rec(0x06054b50, [[0, 2], [0, 2], [files.length, 2], [files.length, 2], [csize, 4], [off, 4], [0, 2]])]), { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" });
    }
    function saveAs(blob, name) { var a = document.createElement("a"), u = URL.createObjectURL(blob); a.href = u; a.download = name; document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 4000); }
    // One document: a status line, the three downloads, and the page itself.
    function showArticle(into, a, fileBase, asText, again) {
      var day = function (t) { return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }); };
      var hasOk = a.approved_md != null, differs = hasOk && a.approved_md !== a.body_md, view = a._view || (hasOk ? "approved" : "draft"), text = view === "approved" && hasOk ? a.approved_md : a.body_md, B = mdBlocks(text);
      into.textContent = ""; var bar = el("div", "docbar"), info = el("div", "docinfo"), dl = el("div", "docdl"), acts = el("div", "docacts"), msg = el("span", "note");
      var rpc = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var act = function (label, fn, cls) { var b = el("button", cls || "btn small", label); b.type = "button"; b.addEventListener("click", function () { fn(b); }); acts.appendChild(b); return b; };
      var run = function (fn, args, b) { b.disabled = true; msg.textContent = ""; rpc(fn, args).then(function (r) { b.disabled = false; if (!r.ok) { msg.textContent = fail(r, "That could not be saved."); return; } if (again) again(); }); };
      info.appendChild(el("b", null, !hasOk ? "Draft, not yet approved" : differs ? "Approved, and a newer version is waiting" : "Approved"));
      if (hasOk) info.appendChild(el("span", "hint", "Version " + a.approved_version + " approved " + day(a.approved_at) + (a._meta && a._meta.approved_name ? " by " + a._meta.approved_name : "") + (a.approved_word ? ", on the word of " + a.approved_word : "") + ". The downloads give the approved copy."));
      else info.appendChild(el("span", "hint", "Built " + day(a.built_at || a.updated_at) + " from your facts that stand. Read it, then approve it. Nothing is published by us: download the approved copy and place it on your website."));
      if (a._meta && a._meta.withdrawn) info.appendChild(el("span", "ckflag bad", a._meta.withdrawn + (a._meta.withdrawn === 1 ? " fact" : " facts") + " behind the approved copy no longer " + (a._meta.withdrawn === 1 ? "stands" : "stand") + ". Approve the newer version, or check the page on your website."));
      if (a.dirty_at) { info.appendChild(el("span", "ckflag", "Waiting to be rebuilt since " + day(a.dirty_at) + ": " + (a.dirty_why || "something behind it changed") + ". Pages are rebuilt once a day.")); act("Rebuild now", function (b) { b.disabled = true; rpc("request_rebuild", { p_tenant: c.id }).then(function (r) { msg.textContent = r.ok ? "Asked for. It takes a few minutes: come back to this page." : fail(r, "That could not be started."); }); }, "btn small ghost"); }
      else if (differs) info.appendChild(el("span", "ckflag", "The page was rebuilt " + day(a.built_at || a.updated_at) + " because something behind it changed. Version " + a.version + " is waiting for you."));
      if (hasOk && a.placed_version != null) info.appendChild(el("span", "hint", "On your website: version " + a.placed_version + ", since " + day(a.placed_at) + (a.placed_version < a.approved_version ? ". The approved copy is newer than the one on your website." : ".")));
      if (differs) { var sw = el("div", "docsw"); [["approved", "Approved copy"], ["draft", "Newer version"], ["diff", "What changed"]].forEach(function (v) { var b = el("button", "subtab" + (view === v[0] ? " on" : ""), v[1]); b.type = "button"; b.addEventListener("click", function () { a._view = v[0]; showArticle(into, a, fileBase, asText, again); }); sw.appendChild(b); }); info.appendChild(sw); }
      if (!a.dirty_at && (!hasOk || differs)) act(hasOk ? "Approve the newer version" : "Approve this page", function (b) { if (needWord()) return; run("approve_page", { p_article: a.id, p_on_word_of: word() }, b); });
      if (hasOk && a.placed_version !== a.approved_version) act(a.placed_version == null ? "We have put this on our website" : "We have updated our website", function (b) { run("mark_page_placed", { p_article: a.id, p_placed: true }, b); }, "btn small ghost");
      if (hasOk && a.placed_version != null) act("It is no longer on our website", function (b) { run("mark_page_placed", { p_article: a.id, p_placed: false }, b); }, "linkish");
      acts.appendChild(msg);
      dl.appendChild(el("span", "hint", hasOk ? "Download" : "Download the draft"));
      var out = hasOk ? a.approved_md : a.body_md, OB = mdBlocks(out);
      [["Markdown", ".md", function () { return new Blob([out], { type: "text/markdown;charset=utf-8" }); }], ["Word", ".docx", function () { return mdDocx(OB); }], ["HTML", ".html", function () { return new Blob([mdHtml(OB, a.title)], { type: "text/html;charset=utf-8" }); }]].concat(asText ? [["Plain text", ".txt", function () { return new Blob([out], { type: "text/plain;charset=utf-8" }); }]] : []).forEach(function (f) {
        var b = el("button", "btn small ghost", f[0]); b.type = "button"; b.title = fileBase + f[1]; b.addEventListener("click", function () { saveAs(f[2](), fileBase + f[1]); }); dl.appendChild(b); });
      bar.appendChild(info); bar.appendChild(dl); into.appendChild(bar); if (acts.children.length > 1) into.appendChild(acts);
      if (view === "diff" && differs) {
        var norm = function (t) { return t.split("\n").map(function (l) { return l.trim(); }).filter(function (l) { return l && !/^Built \d+ \w+ \d{4} from/.test(l) && !/^\|\s*-/.test(l); }); };
        var was = norm(a.approved_md), now = norm(a.body_md), inWas = {}, inNow = {}; was.forEach(function (l) { inWas[l] = 1; }); now.forEach(function (l) { inNow[l] = 1; });
        var gone = was.filter(function (l) { return !inNow[l]; }), come = now.filter(function (l) { return !inWas[l]; }), d = el("div", "docdiff");
        d.appendChild(el("p", "hint", "Lines in the approved copy that the newer version no longer has, then lines that are new. A reworded sentence shows in both."));
        d.appendChild(el("h3", null, "No longer on the page (" + gone.length + ")")); gone.forEach(function (l) { d.appendChild(el("p", "dgone", l.replace(/^[#>|\-* ]+/, "").replace(/\*\*/g, ""))); }); if (!gone.length) d.appendChild(el("p", "hint", "Nothing was removed."));
        d.appendChild(el("h3", null, "New on the page (" + come.length + ")")); come.forEach(function (l) { d.appendChild(el("p", "dcome", l.replace(/^[#>|\-* ]+/, "").replace(/\*\*/g, ""))); }); if (!come.length) d.appendChild(el("p", "hint", "Nothing was added."));
        into.appendChild(d);
      } else into.appendChild(mdDom(B));
    }
    var AFIELDS = "id,slug,title,status,version,updated_at,built_at,body_md,approved_md,approved_version,approved_at,approved_word,dirty_at,dirty_why,placed_version,placed_at";
    function pageMeta() { return authed(function (tk) { return call("/rest/v1/rpc/context_pages", { method: "POST", body: { p_tenant: c.id } }, tk); }).then(function (r) { var m = {}; (r.ok && Array.isArray(r.data) ? r.data : []).forEach(function (x) { m[x.slug] = x; }); return m; }); }
    function getArticle(filter) { return authed(function (tk) { return call("/rest/v1/article?select=" + AFIELDS + "&" + T + "&" + filter + "&limit=1", null, tk); }).then(function (r) { return r.ok && r.data && r.data[0] ? r.data[0] : null; }); }
    function contextDoc(slug, base, what) {
      pane.appendChild(el("p", "lead", what)); wordBar(); var box = el("div"); pane.appendChild(box); box.appendChild(el("p", "empty", "Loading\u2026"));
      (function load() { Promise.all([getArticle("slug=eq." + slug), pageMeta()]).then(function (r) { var a = r[0]; if (!box.isConnected) return; if (!a) { box.textContent = ""; box.appendChild(el("p", "empty", "Not built yet. It is written once your products have facts that stand under Fact checks.")); return; } a._meta = r[1][a.slug]; showArticle(box, a, base === "llms.txt" ? "llms" : base, base === "llms.txt", load); }); })();
    }
    function productPages(o) {
      o = o || { pre: "ctx-product-", route: "product-pages", find: "Find a product", none: "No product pages yet. A page is written for each product with ten or more facts that stand.", nomatch: "No product matches.",
        lead: "One page of facts for each product: what it helps with, who it is for, the specification, and the questions people ask. Every sentence rests on a fact from your own documents. Use them as the product information on your website, as handouts, or as the answer sheet for your team." };
      pane.appendChild(el("p", "lead", o.lead));
      wordBar(); var sumline = el("p", "hint", ""); pane.appendChild(sumline);
      var wrap = el("div", "prodwrap"), side = el("div", "prodlist"), find = document.createElement("input"), ul = el("div", "prodnames"), view = el("div", "prodview"), rows = [], meta = {};
      function stateOf(x) { return !x ? "" : x.dirty_at ? "wait" : x.approved_version == null ? "draft" : (x.differs || x.withdrawn) ? "newer" : "ok"; }
      function refresh(then) { pageMeta().then(function (m) { meta = m; var n = { draft: 0, newer: 0, ok: 0, wait: 0 }; rows.forEach(function (a) { var k = stateOf(meta[a.slug]); if (k) n[k]++; });
        sumline.textContent = rows.length + " pages: " + n.ok + " approved and up to date, " + n.newer + " approved with a newer version waiting, " + n.draft + " not yet approved" + (n.wait ? ", " + n.wait + " waiting to be rebuilt" : "") + "."; draw(); if (then) then(); }); }
      find.type = "search"; find.placeholder = o.find; find.setAttribute("aria-label", o.find); side.appendChild(find); side.appendChild(ul); wrap.appendChild(side); wrap.appendChild(view); pane.appendChild(wrap);
      function open(a, quiet) { Array.prototype.forEach.call(ul.children, function (b) { b.classList.toggle("on", b.dataset.slug === a.slug); }); if (!quiet) setRoute(o.route, a.slug.replace(o.pre, "")); view.textContent = ""; view.appendChild(el("p", "empty", "Loading\u2026"));
        getArticle("slug=eq." + encodeURIComponent(a.slug)).then(function (full) { if (!view.isConnected) return; if (full) { full._meta = meta[full.slug]; showArticle(view, full, full.title.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "").toLowerCase() || "product", false, function () { refresh(function () { open(a, true); }); }); } }); }
      function draw() { var q = find.value.trim().toLowerCase(); ul.textContent = ""; rows.filter(function (a) { return !q || a.title.toLowerCase().indexOf(q) >= 0; }).forEach(function (a) { var b = el("button", "prodname", a.title), k = stateOf(meta[a.slug]); b.type = "button"; b.dataset.slug = a.slug; if (k) { var dot = el("span", "pgdot " + k, ""); dot.title = { ok: "Approved and up to date", newer: "Approved; a newer version is waiting", draft: "Not yet approved", wait: "Waiting to be rebuilt" }[k]; b.insertBefore(dot, b.firstChild); } b.addEventListener("click", function () { open(a); }); ul.appendChild(b); }); if (!ul.children.length) ul.appendChild(el("p", "empty", o.nomatch)); }
      find.addEventListener("input", draw);
      authed(function (tk) { return call("/rest/v1/article?select=slug,title&" + T + "&slug=like." + o.pre + "*&order=title&limit=1000", null, tk); }).then(function (r) {
        if (!wrap.isConnected) return; rows = r.ok && Array.isArray(r.data) ? r.data : [];
        if (!rows.length) { wrap.textContent = ""; wrap.appendChild(el("p", "empty", o.none)); return; }
        refresh(function () { var want = o.pre + route().sub, first = rows.filter(function (a) { return a.slug === want; })[0] || rows[0]; open(first, true); });
      });
    }

    function guidePages() { productPages({ pre: "ctx-guide-", route: "guidance-pages", find: "Find a page", none: "No guidance pages yet. Accept a page in Content Planner and it is written here.", nomatch: "No page matches.",
      lead: "The guidance pages you accepted in Content Planner, written from your own facts: pages that help someone choose, compare or understand. Read each one, approve it, and put it on your website. Every sentence rests on a fact from your own documents." }); }

    // ---- AI answers: what ChatGPT, Gemini and Perplexity say when asked about this company's most important facts.
    // ---- Content Planner: the guidance pages a company should have, chosen by the cluster rules. It proposes; a person decides.
    var PK = { pillar: "Category page", type: "Type page", howto: "How to choose", tool: "Which one do I need", comparison: "Comparison", setting: "For a sector or setting", problem: "A problem solved",
               explainer: "Explainer", safety: "Rules, standards and safe use", cost: "Cost and ways to buy", fitment: "For use with another maker's equipment" };
    var KIND_ORDER = ["pillar", "type", "howto", "tool", "comparison", "setting", "problem", "explainer", "safety", "cost", "fitment"];
    var OUTLINE = {
      pillar: ["The category named as buyers search for it, in the heading, the title and the first sentence.", "A short answer to what the category is and who it is for.", "A link down to each type page, and to the guides.", "A note saying what the word means here, where it could mean something else."],
      type: ["A first paragraph that says what this type is and who it is for.", "A table of what you sell of this type, with the figures your documents state.", "The questions people are heard asking, as headings, each answered from your facts.", "A link up to the category page."],
      howto: ["The things to settle, in the order a buyer should settle them.", "At each step, the fact that decides it, from your documents.", "A link to each type page at the point where the reader would choose it."],
      tool: ["Starts from the buyer's situation, not from what you sell.", "Each situation narrows to a type, with the reason.", "Does not decide anyone's own case for them."],
      comparison: ["One table, the same columns for each side, every figure from your documents.", "The differences your facts state, one at a time.", "When each is the one to choose, only where a fact says who it is for.", "Links to the two pages it compares."],
      setting: ["What this sector or setting needs that others do not, where your facts say so.", "Which of the things you sell your documents say are for it.", "The questions people in that setting are heard asking."],
      problem: ["The difficulty, in the words people use for it.", "What you sell that your facts say addresses it, and how.", "What it does not do."],
      explainer: ["What the thing is and how it works, as your documents state it.", "What its terms mean.", "Links to the pages where a reader would go next."],
      safety: ["What the rule, standard or risk is, with the source named.", "What your documents require for what you sell: what to check, how often, and who is responsible.", "Where your guidance ends and a professional's judgement begins."],
      cost: ["Only what your documents state about price, funding, hire and purchase.", "What is included for the price, where stated."],
      fitment: ["The first sentence answers whether what you sell works with their equipment, and what decides it.", "A table of which of yours fit which of theirs, each row from a document.", "What must be checked before use, and by whom.", "Their trade marks acknowledged. No claim of approval you do not hold."] };
    function contentPlanner() {
      var timer = null;
      pane.appendChild(el("p", "lead", "The guidance pages your website could have: one for each group of things you sell that people search for, guides to choosing, comparisons, and answers to the problems people are heard having. These are the pages an AI assistant reads when someone asks about a problem and not about a product. More pages are offered here than you will want: choose the ones that fit. Each is proposed for a reason you can read, and nothing is written until you accept it."));
      wordBar();
      var wrap = el("div"); pane.appendChild(wrap); wrap.appendChild(el("p", "empty", "Loading\u2026"));
      var may = manage || canAnswer();
      function load() {
        authed(function (tk) { return call("/rest/v1/rpc/content_planner", { method: "POST", body: { t: c.id } }, tk); }).then(function (r) {
          if (!wrap.isConnected) return; wrap.textContent = "";
          var ks = (r.ok && r.data || []).filter(function (k) { return (k.pages || []).length; });
          clearTimeout(timer); if (ks.some(function (k) { return k.pages.some(function (g) { return g.writing; }); })) timer = setTimeout(function () { if (wrap.isConnected) load(); }, 20000);   // a page is being written: look again
          if (!ks.length) { wrap.appendChild(el("p", "empty", r.ok ? "No plan has been made yet. It is made from your products and facts once they are in." : fail(r, "This could not be loaded."))); return; }
          var all = []; ks.forEach(function (k) { k.pages.forEach(function (p) { all.push(p); }); });
          function n(s) { return all.filter(function (p) { return p.status === s; }).length; }
          var sum = panel(wrap, "Where the plan stands"), tb = table(sum, ["Category", "What you sell", "On your website", "Proposed", "Accepted", "AI assistants named you"]);
          ks.forEach(function (k) { function m(s) { return k.pages.filter(function (p) { return p.status === s && p.intent !== "wrong"; }).length; }
            row(tb, [k.name, String(k.products), String(m("exists")), String(m("proposed")), String(m("accepted") + m("drafted")), k.asked ? k.named + " of " + k.asked + " answers" : "not tracked yet"], [0, 0, 0, 0, 0, k.asked >= 10 && k.named / k.asked < .1]); });
          sum.appendChild(el("p", "hint", n("proposed") + " pages are proposed and " + n("exists") + " are already on your website. The last column is from Prompt tracking: how often the assistants named you when asked about this subject with no brand in the question. We cannot promise a page will change that. Prompt tracking is how you will see whether it did."));
          ks.forEach(function (k) {
            var p = panel(wrap, k.name, "Buyers search for \u201c" + k.head_term + "\u201d" + (k.head_volume ? ", about " + num(k.head_volume) + " times a month" : "") + ". " + k.products + " of the things you sell are in this category" + ((k.types || []).length ? ", in " + k.types.length + " types" : "") + "."
              + ((k.head_candidates || []).filter(function (x) { return x.volume != null; }).length > 1 ? " Phrases tested for the category: " + k.head_candidates.filter(function (x) { return x.volume != null; }).map(function (x) { return "\u201c" + x.term + "\u201d " + num(x.volume) + (x.intent === "wrong" ? " (set aside: " + (x.note || "means something else") + ")" : ""); }).join(", ") + "." : ""));
            function group(title, list, hint, shut) {
              if (!list.length) return; var into = p;
              if (shut) { into = el("details", "more fold"); into.appendChild(el("summary", null, title + " (" + list.length + ")")); p.appendChild(into); } else p.appendChild(el("h3", "sect", title + " (" + list.length + ")"));
              if (hint) into.appendChild(el("p", "hint", hint));
              list.forEach(function (g) { into.appendChild(card(g)); }); }
            function card(g) {
              var d = el("div", "conflict plan"), top = el("div", "sigs"), prio = g.score >= 5 ? "High" : g.score >= 3.5 ? "Medium" : "Low";
              d.appendChild(el("h3", null, g.title));
              top.appendChild(el("span", "sig ai", PK[g.kind]));
              if (g.status === "proposed" && g.intent !== "wrong") top.appendChild(el("span", "sig", prio + " priority"));
              top.appendChild(el("span", "sig", g.volume ? num(g.volume) + " searches a month for \u201c" + g.owns + "\u201d" : "No searches reported for \u201c" + g.owns + "\u201d"));
              if (g.heard) top.appendChild(el("span", "sig", "Asked about in " + g.heard + " conversation" + (g.heard === 1 ? "" : "s")));
              d.appendChild(top);
              if (g.exists_url) { var ln = el("p", "hint"); ln.appendChild(document.createTextNode("Already on your website: ")); var a2 = el("a", null, g.exists_url.replace(/^https?:\/\/(www\.)?/, "")); a2.href = g.exists_url; a2.target = "_blank"; a2.rel = "noopener"; ln.appendChild(a2); d.appendChild(ln); return d; }
              if (g.intent === "wrong") { d.appendChild(el("p", "ckflag bad", "Set aside. People searching \u201c" + g.owns + "\u201d mostly want something else. " + g.intent_note)); return d; }
              if (g.intent === "ok") d.appendChild(el("p", "hint", "The search was checked against the live results: " + g.intent_note));
              d.appendChild(el("p", null, g.why));
              if (g.kind !== "pillar" && g.kind !== "howto" && g.kind !== "tool" && (g.products || []).length <= 12) d.appendChild(el("p", "hint", "Covers: " + g.products.join(", ") + "."));
              if (g.facts < 10) d.appendChild(el("p", "ckflag bad", "Only " + g.facts + " facts are in use for what this page covers. The facts come first: a page cannot be written from fewer than 10."));
              else d.appendChild(el("p", "hint", num(g.facts) + " facts in use for what this page covers."));
              if ((g.questions || []).length) { var q = el("details", "more"); q.appendChild(el("summary", null, "What people are heard asking (" + g.questions.length + ")")); var ul = el("ul", "helpsteps"); g.questions.forEach(function (x) { ul.appendChild(el("li", null, x.q + " (" + x.n + " conversation" + (x.n === 1 ? "" : "s") + ")")); }); q.appendChild(ul); d.appendChild(q); }
              var o = el("details", "more"); o.appendChild(el("summary", null, "What goes on a page of this kind")); var ol = el("ul", "helpsteps"); OUTLINE[g.kind].forEach(function (x) { ol.appendChild(el("li", null, x)); }); o.appendChild(ol); d.appendChild(o);
              if (g.status !== "proposed") { d.appendChild(el("p", "hint", (g.status === "accepted" ? "Accepted" : g.status === "rejected" ? "Not wanted" : "Accepted and written") + (g.decided_at ? " on " + day(g.decided_at, true) : "") + (g.reason ? ": " + g.reason : "."))); }
              if (g.writing) d.appendChild(el("p", "ckflag", "Being written now from your facts. This takes a few minutes."));
              else if (g.status === "accepted" && g.written_note) d.appendChild(el("p", "ckflag bad", "Not written: " + g.written_note + "."));
              if (g.draft) { var dl = el("p", null, ""), go2 = el("button", "linkish", g.draft.approved ? "Open the approved page in Guidance pages" : "Read the draft in Guidance pages and approve it"); go2.type = "button"; go2.addEventListener("click", function () { goTo("guidance-pages"); });
                dl.appendChild(document.createTextNode("Draft built " + day(g.draft.built_at, true) + ": " + (g.written_note || "") + ". ")); dl.appendChild(go2); d.appendChild(dl); }
              if ((g.gaps || []).length) { var gp = el("details", "more"); gp.open = true; gp.appendChild(el("summary", null, "Questions your documents could not answer (" + g.gaps.length + ")")); var gu = el("ul", "helpsteps"); g.gaps.forEach(function (x) { gu.appendChild(el("li", null, x)); });
                gp.appendChild(gu); gp.appendChild(el("p", "hint", "People are heard asking these, and nothing in your documents answers them. Add a document that does, and write the page again.")); d.appendChild(gp); }
              if (may && (g.status === "accepted" || g.status === "drafted") && !g.writing) { var wa = el("button", "btn small ghost", g.draft ? "Write it again from the facts as they stand" : "Try writing it again"), wm = el("span", "note"); wa.type = "button";
                wa.addEventListener("click", function () { if (needWord()) return; wa.disabled = true; authed(function (tk) { return call("/rest/v1/rpc/plan_decide", { method: "POST", body: { p_page: g.id, p_choice: "write", p_on_word_of: word() } }, tk); }).then(function (x) { if (x.ok) load(); else { wa.disabled = false; wm.textContent = fail(x, "That could not be started."); } }); });
                var wr = el("div", "pacts"); wr.appendChild(wa); wr.appendChild(wm); d.appendChild(wr); }
              if (may && g.status !== "drafted") {
                var acts = el("div", "pacts"), msg = el("span", "note"), why = document.createElement("input"); why.type = "text"; why.className = "whybox"; why.placeholder = "Reason, if it is not wanted"; why.setAttribute("aria-label", "Reason");
                function send(choice) { if (choice !== "reset" && needWord()) return; if (choice === "reject" && why.value.trim().length < 5) { msg.textContent = "Say why in the box first."; why.focus(); return; }
                  d.classList.add("busy"); authed(function (tk) { return call("/rest/v1/rpc/plan_decide", { method: "POST", body: { p_page: g.id, p_choice: choice, p_text: choice === "reject" ? why.value : "", p_on_word_of: word() } }, tk); }).then(function (x) { d.classList.remove("busy"); if (x.ok) load(); else msg.textContent = fail(x, "That could not be saved."); }); }
                if (g.status === "proposed") { var ok = el("button", "btn", "Accept and write this page"), no = el("button", "btn ghost", "Not wanted"); ok.type = no.type = "button"; ok.addEventListener("click", function () { send("accept"); }); no.addEventListener("click", function () { send("reject"); }); acts.appendChild(ok); acts.appendChild(why); acts.appendChild(no); }
                else { var un = el("button", "linkish", "Undo this decision"); un.type = "button"; un.addEventListener("click", function () { send("reset"); }); acts.appendChild(un); }
                acts.appendChild(msg); d.appendChild(acts);
              }
              return d;
            }
            var ps = k.pages;
            group("Accepted", ps.filter(function (g) { return g.status === "accepted" || g.status === "drafted"; }));
            var open = ps.filter(function (g) { return g.status === "proposed" && g.intent !== "wrong"; });
            if (open.length) { p.appendChild(el("h3", "sect", "Proposed (" + open.length + ")")); p.appendChild(el("p", "hint", "By kind of page, highest priority first within each. Priority weighs the kind of page, how often the search is made, how often the subject comes up in conversations, and whether the assistants leave you out. It is a judgement, not a forecast of visits.")); }
            KIND_ORDER.forEach(function (kd, i) { group(PK[kd], open.filter(function (g) { return g.kind === kd; }), "", true); });
            group("Already on your website", ps.filter(function (g) { return g.status === "exists"; }), "Matched by title and address. If a match is wrong, tell us through Help.", true);
            group("Set aside", ps.filter(function (g) { return g.intent === "wrong" && g.status === "proposed"; }), "", true);
            group("Not wanted", ps.filter(function (g) { return g.status === "rejected"; }), "", true);
          });
        });
      }
      load();
    }

    // ---- Home: what needs a person, then where things stand. What is waiting comes first.
    function num(n) { return (n || 0).toLocaleString("en-GB"); }
    function day(x, long) { return new Date(x).toLocaleDateString("en-GB", { day: "numeric", month: long ? "long" : "short" }); }
    function homePage() {
      var wrap = el("div"); pane.appendChild(wrap); wrap.appendChild(el("p", "empty", "Loading\u2026"));
      authed(function (tk) { return call("/rest/v1/rpc/dashboard", { method: "POST", body: { t: c.id } }, tk); }).then(function (r) {
        if (!wrap.isConnected) return; wrap.textContent = "";
        var d = r.ok && r.data; if (!d) { wrap.appendChild(el("p", "empty", fail(r, "This could not be loaded."))); return; }
        var a = d.answers || {}, todo = [];
        function add(n, one, many, why, slug, label) { if (n > 0) todo.push({ text: n === 1 ? one : many.replace("#", num(n)), why: why, slug: slug, label: label }); }
        add(d.setup, "1 set-up proposal is waiting for your decision", "# set-up proposals are waiting for your decision", "Forum tracking uses them to decide what to look for.", "set-up", "Open Set-up");
        add(d.contradictions, "Your documents disagree with each other in 1 place", "Your documents disagree with each other in # places", "Until someone settles it, neither version is used on a page.", "contradictions", "Settle");
        add(d.external, "Another website says something different from your documents in 1 place", "Other websites say something different from your documents in # places", "Say which is right, so the wrong one can be followed up.", "external-contradictions", "Review");
        add(d.versions, "1 document may be a newer version of one we already hold", "# documents may be newer versions of ones we already hold", "Confirm which one stands, so old figures are set aside.", "documents", "Open Documents");
        add(d.facts_waiting, "1 fact is waiting to be checked by a person", "# facts are waiting to be checked by a person", "They are not used on any page until they are confirmed.", "unverified-facts", "Check");
        add(d.pages_unapproved, "1 page is written and waiting for your approval", "# pages are written and waiting for your approval", "Nothing is ready for your website until it is approved.", "product-pages", "Open Product pages");
        add(d.pages_newer, "1 approved page has a newer version", "# approved pages have a newer version", "The facts behind them changed after you approved.", "product-pages", "Open Product pages");
        add(d.pages_not_placed, "1 approved page is not on your website yet", "# approved pages are not on your website yet", "Copy each one to your site, then mark it as placed.", "product-pages", "Open Product pages");
        add(a.wrong, "1 answer from an AI assistant disagreed with your facts", "# answers from AI assistants disagreed with your facts", "Read what was said. Sometimes it is our fact that needs correcting.", "prompt-coverage", "See the answers");
        var late = el("div"); wrap.appendChild(late);
        authed(function (tk) { return call("/rest/v1/rpc/setup_stalls", { method: "POST", body: { p_tenant: c.id } }, tk); }).then(function (sr) {
          var rows = sr.ok && sr.data || []; if (!rows.length || !late.isConnected) return;
          var lp = el("div", "panel warn"); lp.setAttribute("data-vc", "setup-late"); lp.appendChild(el("h2", null, "Part of your set-up is late"));
          rows.forEach(function (x) { lp.appendChild(el("p", null, x.label + ": " + (x.stopped ? "this has stopped." : "this is taking longer than it should.") + (x.told ? " We have been told and are looking at it." : ""))); });
          lp.appendChild(el("p", "hint", "Everything already found is kept and you can use it now. You do not need to do anything.")); late.appendChild(lp);
        });
        var p1 = el("div", "panel"); wrap.appendChild(p1); p1.appendChild(el("h2", null, "Things to do"));
        if (!todo.length) p1.appendChild(el("p", "hint", "Nothing is waiting for you."));
        todo.forEach(function (x) { var row = el("div", "todo"), tx = el("div"), b = el("button", "btn ghost", x.label); b.type = "button";
          tx.appendChild(el("b", null, x.text + ".")); tx.appendChild(el("span", "hint", x.why)); b.addEventListener("click", function () { goTo(x.slug); }); row.appendChild(tx); row.appendChild(b); p1.appendChild(row); });
        var p2 = el("div", "panel"); wrap.appendChild(p2); p2.appendChild(el("h2", null, "Where things stand"));
        var tiles = el("div", "tiles"); p2.appendChild(tiles);
        function tile(head, big, what, sub, slug) { var t = el("button", "tile"); t.type = "button"; t.appendChild(el("span", "tile-h", head)); t.appendChild(el("b", "big", big)); t.appendChild(el("span", "sub", what)); if (sub) t.appendChild(el("span", "sub dim", sub)); t.addEventListener("click", function () { goTo(slug); }); tiles.appendChild(t); }
        tile("Sources", num(d.documents), "documents held", (d.unread ? num(d.unread) + " not read yet. " : "") + (d.last_scan ? "Website last read " + day(d.last_scan) + "." : "Website not read yet."), "sources");
        tile("Facts", num(d.facts_stand), "facts in use", num(d.facts_confirmed) + " of them confirmed by a person.", "verified-facts");
        tile("Pages", num(d.pages), "product pages written", num(d.pages_placed) + " on your website.", "product-pages");
        tile("AI answers", a.n ? a.wrong + " of " + a.n : "0", a.n ? "answers about your products were wrong" : "answers collected so far", a.n ? (a.days < 5 ? "Day " + a.days + " of 5: a first look, not a reading." : "Asked on " + a.days + " days.") + (a.cat_n ? " Named in " + a.cat_named + " of " + a.cat_n + " answers to questions with no brand." : "") : "", "prompt-tracking");
        tile("Conversations", num(d.threads_open), "open on the forum list", num(d.threads_new) + " found in the last 7 days.", "forum-list");
      });
    }

    // ---- Prompt tracking: a fixed set of questions put to AI assistants again and again. Four pages read one result.
    var EN = { chatgpt: "ChatGPT", gemini: "Gemini", perplexity: "Perplexity", google_aim: "Google AI Mode", claude_off: "Claude, search off" }, ECOL = { chatgpt: "#102941", gemini: "#B4691F", perplexity: "#2F7F86", google_aim: "#7A4E9A", claude_off: "#7B8794" };
    function prompts(lead, draw) {
      pane.appendChild(el("p", "lead", lead));
      var wrap = el("div"); pane.appendChild(wrap); wrap.appendChild(el("p", "empty", "Loading\u2026"));
      authed(function (tk) { return call("/rest/v1/rpc/prompt_tracking", { method: "POST", body: { t: c.id } }, tk); }).then(function (r) {
        if (!wrap.isConnected) return; wrap.textContent = "";
        var d = r.ok && r.data;
        if (!d || !(d.questions || []).length) { wrap.appendChild(el("p", "empty", r.ok ? "No questions have been chosen yet." : fail(r, "This could not be loaded."))); return; }
        d.engs = Object.keys(EN).filter(function (e) { return (d.series || []).some(function (s) { return s.engine === e; }); });
        d.cut = d.questions.filter(function (q) { return q.retired_at; }); d.questions = d.questions.filter(function (q) { return !q.retired_at; });
        d.live = d.engs.filter(function (e) { return e !== "claude_off"; });
        d.facts = d.questions.filter(function (q) { return q.kind === "fact"; }); d.cats = d.questions.filter(function (q) { return q.kind === "category"; });
        var days = d.days || 0;
        wrap.appendChild(el("p", days < 5 ? "ckflag bad" : "hint", !days ? "The questions are chosen. No answers have been collected yet." : days < 5 ? "Day " + days + " of 5. An assistant gives a different answer each time it is asked, so one day is a draw, not a reading. Treat everything here as a first look until five days are in." : "Asked on " + days + " different days, most recently " + day(d.last_run, true) + "."));
        if (days) draw(wrap, d);
      });
    }
    function panel(wrap, title, hint) { var p = el("div", "panel"); wrap.appendChild(p); p.appendChild(el("h2", null, title)); if (hint) p.appendChild(el("p", "hint", hint)); return p; }
    function table(p, heads) { var tb = el("table", "spec"), hr = el("tr"); heads.forEach(function (h) { hr.appendChild(el("th", null, h)); }); tb.appendChild(hr); p.appendChild(tb); return tb; }
    function row(tb, cells, bad) { var tr = el("tr"); cells.forEach(function (v, i) { var td = el("td"); if (v && v.nodeType) td.appendChild(v); else td.textContent = v; if (bad && bad[i]) td.className = "bad"; tr.appendChild(td); }); tb.appendChild(tr); return tr; }
    function of(a, n) { return n ? a + " of " + n : "\u2013"; }
    function promptOverview() {
      prompts("What AI assistants say when someone asks about your products. The questions are fixed and come from your own facts. They are asked again and again, so you can see whether the answers change once your pages are on your website.", function (wrap, d) {
        var S = d.series, M = { wrong: ["Wrong answers", "n", "wrong"], right: ["Right answers", "n", "right"], named: ["Named you, no brand in the question", "cat_n", "cat_named"], cited: ["Your website among the sources", "with_sources", "cited"] };
        function sum(e, k) { return S.reduce(function (a, s) { return a + (s.engine === e ? s[k] || 0 : 0); }, 0); }
        var p1 = panel(wrap, "The reading so far", "Each assistant is its own row. The rows are never added together, because each assistant finds its answers a different way.");
        var tb = table(p1, ["Assistant", "Wrong", "No specific answer", "Right", "Named you when no brand was in the question", "Your website among its sources"]);
        d.engs.forEach(function (e) { var n = sum(e, "n"); row(tb, [EN[e], of(sum(e, "wrong"), n), of(sum(e, "absent"), n), of(sum(e, "right"), n), of(sum(e, "cat_named"), sum(e, "cat_n")), of(sum(e, "cited"), sum(e, "with_sources"))], [0, sum(e, "wrong") > 0]); });
        var failed = d.engs.reduce(function (a, e) { return a + sum(e, "failed"); }, 0);
        if (d.engs.indexOf("claude_off") >= 0) p1.appendChild(el("p", "hint", "Claude, search off answers from what the model already holds, with no web search and so no sources. It shows what is known about you before anyone looks you up. It moves slowly, through coverage on other websites, where the live assistants can move within weeks of a change to your own site."));
        if (failed) p1.appendChild(el("p", "hint", failed + " question" + (failed === 1 ? "" : "s") + " got no answer because of a fault at the provider. Those are left out of every count, not counted as wrong."));
        var p2 = panel(wrap, "Day by day", "One point for each day the questions were asked. A move smaller than about 15 points between two days is the assistants varying, not a change.");
        var seg = el("div", "seg"), holder = el("div"), cur = "wrong"; p2.appendChild(seg); p2.appendChild(holder);
        var dates = []; S.forEach(function (s) { if (dates.indexOf(s.d) < 0) dates.push(s.d); }); dates.sort();
        function cell(e, dt, m) { var s = S.filter(function (x) { return x.engine === e && x.d === dt; })[0]; return s && s[M[m][1]] ? { a: s[M[m][2]], n: s[M[m][1]] } : null; }
        function paint() {
          holder.textContent = "";
          if (dates.length > 1) {
            var W = 720, H = 230, L = 44, R = 130, T = 14, B = 30, ns = "http://www.w3.org/2000/svg", top = 0;
            d.engs.forEach(function (e) { dates.forEach(function (dt) { var x = cell(e, dt, cur); if (x) top = Math.max(top, x.a / x.n); }); }); top = Math.max(.1, Math.ceil(top * 10) / 10);
            var svg = document.createElementNS(ns, "svg"); svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.setAttribute("class", "chart"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", M[cur][0] + " by day, one line for each assistant. The table below gives the same figures.");
            function mk(tag, at, text) { var n = document.createElementNS(ns, tag); Object.keys(at).forEach(function (k) { n.setAttribute(k, at[k]); }); if (text != null) n.textContent = text; svg.appendChild(n); return n; }
            function X(i) { return L + (W - L - R) * i / (dates.length - 1); } function Y(v) { return T + (H - T - B) * (1 - v / top); }
            [0, top / 2, top].forEach(function (v) { mk("line", { x1: L, x2: W - R, y1: Y(v), y2: Y(v), stroke: "rgba(16,41,65,.14)" }); mk("text", { x: L - 8, y: Y(v) + 4, "text-anchor": "end", "class": "ax" }, Math.round(v * 100) + "%"); });
            dates.forEach(function (dt, i) { if (dates.length <= 8 || i % Math.ceil(dates.length / 8) === 0 || i === dates.length - 1) mk("text", { x: X(i), y: H - 8, "text-anchor": "middle", "class": "ax" }, day(dt)); });
            var ends = [];
            d.engs.forEach(function (e) { var pts = []; dates.forEach(function (dt, i) { var x = cell(e, dt, cur); if (x) pts.push([X(i), Y(x.a / x.n)]); });
              if (pts.length > 1) mk("polyline", { points: pts.map(function (p) { return p.join(","); }).join(" "), fill: "none", stroke: ECOL[e], "stroke-width": 2 });
              pts.forEach(function (p) { mk("circle", { cx: p[0], cy: p[1], r: 3.5, fill: ECOL[e] }); }); if (pts.length) ends.push({ e: e, y: pts[pts.length - 1][1] }); });
            ends.sort(function (a, b) { return a.y - b.y; }).forEach(function (x, i, all) { if (i && x.y - all[i - 1].y < 14) x.y = all[i - 1].y + 14; mk("text", { x: W - R + 10, y: x.y + 4, fill: ECOL[x.e], "class": "ax lab" }, EN[x.e]); });
            holder.appendChild(svg);
          } else holder.appendChild(el("p", "hint", "One day so far. The line starts when the second day is in."));
          var tb2 = table(holder, ["Day"].concat(d.engs.map(function (e) { return EN[e]; })));
          dates.forEach(function (dt) { row(tb2, [day(dt, true)].concat(d.engs.map(function (e) { var x = cell(e, dt, cur); return x ? x.a + " of " + x.n : "not asked"; }))); });
        }
        Object.keys(M).forEach(function (m) { var b = el("button", "segb", M[m][0]); b.type = "button"; b.setAttribute("aria-pressed", m === cur ? "true" : "false"); b.addEventListener("click", function () { cur = m; Array.prototype.forEach.call(seg.children, function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); paint(); }); seg.appendChild(b); });
        paint();
        var placed = d.facts.filter(function (q) { return q.placed_at; });
        var p3 = panel(wrap, "Before and after your pages");
        if (!placed.length) p3.appendChild(el("p", "hint", "None of these products has its page on your website yet, so everything here is the before. When you mark a page as on your website, answers from that day on are counted apart."));
        else { var tb3 = table(p3, ["Assistant", "Right before the page was up", "Right since"]);
          d.engs.forEach(function (e) { var b = [0, 0], af = [0, 0]; placed.forEach(function (q) { (((q.cells || {})[e] || {}).runs || []).forEach(function (r) { if (r.v !== "right" && r.v !== "wrong" && r.v !== "absent") return; var t = r.d >= q.placed_at.slice(0, 10) ? af : b; t[1]++; if (r.v === "right") t[0]++; }); }); row(tb3, [EN[e], of(b[0], b[1]), of(af[0], af[1])]); });
          p3.appendChild(el("p", "hint", placed.length + " of " + d.facts.length + " questions are about a product whose page is on your website. Other things change over the same weeks, so read this beside the products whose pages are not up yet.")); }
        var p4 = panel(wrap, "What was asked, and how", "Set " + d.cohort + ", fixed on " + day(d.frozen_at, true) + ": " + d.facts.length + " questions about your facts and " + d.cats.length + " with no brand in them. The questions do not change, so one day can be compared with another.");
        var tb4 = table(p4, ["Assistant", "Model that answered", "Since"]);
        d.engs.forEach(function (e) { var seen = []; S.filter(function (s) { return s.engine === e; }).forEach(function (s) { if (!seen.length || seen[seen.length - 1].m !== s.model) seen.push({ m: s.model, d: s.d }); });
          seen.forEach(function (x, i) { row(tb4, [i ? "" : EN[e], x.m + (i ? " (changed)" : ""), day(x.d, true)], [0, i > 0]); }); });
        p4.appendChild(el("p", "hint", "If a provider changes its model, the answers can move for that reason alone. A change is marked here."));
        p4.appendChild(el("p", "hint", "How to read it. The assistants are asked by program, signed out, with web search on, from your country. That is close to, but not the same as, what a person sees in the app. Each answer is scored by a model against your fact as it stood when the question was fixed. A wrong score is worth checking by eye, and sometimes it is our fact that needs correcting."));
      });
      var deepHost = el("div"); pane.appendChild(deepHost); linePicker(deepHost);   // which product lines are followed in depth, and adding more
    }
    function promptCoverage() {
      prompts("Every question, and how each assistant answered it each time. Questions with the most gaps come first.", function (wrap, d) {
        var seg = el("div", "seg"), holder = el("div"), kind = "fact"; wrap.appendChild(seg); wrap.appendChild(holder);
        function gap(q, e) { var x = (q.cells || {})[e]; if (!x) return 0; return q.kind === "fact" ? (x.wrong > 0 || (x.right === 0 && x.n > x.failed) ? 1 : 0) : (x.named === 0 && x.n > x.failed ? 1 : 0); }
        function gaps(q) { return d.live.reduce(function (a, e) { return a + gap(q, e); }, 0); }
        var may = manage || canAnswer();
        var WORD = { right: "right", wrong: "wrong", absent: "no specific answer", named: "named you", not_named: "did not name you" }, CLS = { right: "r", wrong: "w", absent: "a", named: "r", not_named: "a" };
        function paint() {
          holder.textContent = ""; var list = (kind === "fact" ? d.facts : d.cats).slice().sort(function (a, b) { return gaps(b) - gaps(a) || b.score - a.score; });
          var p = panel(holder, kind === "fact" ? "Questions about your facts" : "Questions with no brand in them", kind === "fact" ? "Each names a product and has one right answer, taken from your documents. A gap is an assistant that gave a wrong answer, or never gave the right one." : "Written from what people are seen asking in public. A gap is an assistant that never named you.");
          var key = el("p", "hint dots"); [["r", kind === "fact" ? "right" : "named you"], kind === "fact" ? ["w", "wrong"] : null, ["a", kind === "fact" ? "no specific answer" : "did not name you"]].filter(Boolean).forEach(function (k) { key.appendChild(el("i", "dot " + k[0])); key.appendChild(document.createTextNode(k[1] + "   ")); }); key.appendChild(document.createTextNode("One mark for each day asked, oldest first. Select a question to read the answers.")); p.appendChild(key);
          var tb = table(p, ["Question"].concat(d.engs.map(function (e) { return EN[e]; })).concat(["Gaps"]));
          list.forEach(function (q) {
            var qc = el("div"); qc.appendChild(el("b", null, q.question)); if (q.product) qc.appendChild(el("span", "hint", q.product));
            var cells = [qc].concat(d.engs.map(function (e) { var x = (q.cells || {})[e], s = el("span", "dots"); if (!x) { s.textContent = "not asked"; return s; }
              var said = []; x.runs.forEach(function (r) { if (!r.answer) { said.push("no answer"); return; } s.appendChild(el("i", "dot " + CLS[r.v])); said.push(WORD[r.v]); }); s.setAttribute("aria-label", said.join(", ")); s.title = said.join(", "); return s; }));
            var g = gaps(q), tr = row(tb, cells.concat([g + " of " + d.live.length + (q.note ? " \u270e" : "")]), cells.map(function () { return 0; }).concat([g > 0])); tr.className = "rowlink"; tr.tabIndex = 0; tr.setAttribute("role", "button"); tr.setAttribute("aria-expanded", "false");
            var more = null;
            function toggle() {
              if (more) { more.remove(); more = null; tr.setAttribute("aria-expanded", "false"); return; }
              more = el("tr", "rowmore"); var td = el("td"); td.colSpan = d.engs.length + 2; more.appendChild(td); tr.setAttribute("aria-expanded", "true");
              var sig = el("div", "sigs");
              if (q.kind === "fact") { td.appendChild(el("p", "hint", "Your fact: " + q.expected)); sig.appendChild(el("span", "sig", "Importance " + q.importance + " of 5")); if (q.why) td.appendChild(el("p", "hint", "Why it matters: " + q.why));
                sig.appendChild(el("span", "sig", q.search_volume ? num(q.search_volume) + " searches a month for \u201c" + q.search_query + "\u201d" : "No searches reported for \u201c" + q.search_query + "\u201d")); }
              else if (q.why) td.appendChild(el("p", "hint", q.why));
              if (q.heard) sig.appendChild(el("span", "sig", "Heard in " + q.heard + " conversation" + (q.heard === 1 ? "" : "s")));
              if (q.placed_at) sig.appendChild(el("span", "sig", "Page on your website since " + day(q.placed_at)));
              if (sig.children.length) td.appendChild(sig);
              d.engs.forEach(function (e) { var x = (q.cells || {})[e]; if (!x) return;
                x.runs.slice().reverse().forEach(function (r, i) { if (!r.answer) return; var w = el("details", "more"), su = el("summary"); su.appendChild(el("b", null, EN[e] + ", " + day(r.d) + ": ")); su.appendChild(document.createTextNode(WORD[r.v] + (r.note ? ". " + r.note : "") + (q.kind === "category" && r.first ? ". First named: " + r.first : "")));
                  w.appendChild(su); w.appendChild(el("p", "hint", r.answer + (r.answer.length >= 900 ? "\u2026" : ""))); if ((r.sources || []).length) w.appendChild(el("p", "hint", "Sources it gave: " + r.sources.map(function (u) { return u.replace(/^https?:\/\/(www\.)?/, "").slice(0, 70); }).join(", ")));
                  if (!i && r.v === "wrong") w.open = true; td.appendChild(w); }); });
              var nb = el("div", "qnote"), lab = el("label", null, "Your note on this question"), ta = document.createElement("textarea"), acts = el("div", "pacts"), msg = el("span", "note");
              ta.rows = 2; ta.maxLength = 600; ta.value = q.note || ""; ta.id = "n" + q.id; lab.htmlFor = ta.id; ta.disabled = !may; nb.appendChild(lab); nb.appendChild(ta);
              if (q.note_at) nb.appendChild(el("span", "hint", "Last changed " + day(q.note_at, true) + "."));
              if (may) {
                var sv = el("button", "btn ghost", "Save note"), cut = el("button", "linkish", "Stop asking this question"); sv.type = cut.type = "button";
                function send(choice, text, after) { authed(function (tk) { return call("/rest/v1/rpc/prompt_decide", { method: "POST", body: { p_question: q.id, p_choice: choice, p_text: text } }, tk); }).then(function (x) { if (x.ok) after(); else msg.textContent = fail(x, "That could not be saved."); }); }
                sv.addEventListener("click", function () { send("note", ta.value, function () { q.note = ta.value.trim(); msg.textContent = "Saved."; }); });
                cut.addEventListener("click", function () {
                  if (cut.dataset.armed) { if (ta.value.trim().length < 5) { msg.textContent = "Say why in the box above first."; ta.focus(); return; } send("cut", ta.value, function () { pane.textContent = ""; promptCoverage(); }); return; }
                  cut.dataset.armed = "1"; cut.textContent = "Confirm: stop asking it"; msg.textContent = "Write the reason in the box above. The question and its answers are kept, and it can be brought back."; ta.value = ""; ta.focus(); });
                acts.appendChild(sv); acts.appendChild(cut); acts.appendChild(msg); nb.appendChild(acts);
              }
              td.appendChild(nb);
              tr.parentNode.insertBefore(more, tr.nextSibling);
            }
            tr.addEventListener("click", toggle); tr.addEventListener("keydown", function (ev) { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggle(); } });
          });
          var gone = d.cut.filter(function (q) { return q.kind === kind; });
          if (gone.length) { var pc = panel(holder, "Questions no longer asked", "Kept with the reason, so the record shows what was dropped and why. Their answers are left out of every count.");
            gone.forEach(function (q) { var k = el("div", "todo"), tx = el("div"); tx.appendChild(el("b", null, q.question)); tx.appendChild(el("span", "hint", "Stopped " + day(q.retired_at, true) + ": " + q.retired_why)); k.appendChild(tx);
              if (may) { var rb = el("button", "btn ghost", "Ask it again"); rb.type = "button"; rb.addEventListener("click", function () { authed(function (tk) { return call("/rest/v1/rpc/prompt_decide", { method: "POST", body: { p_question: q.id, p_choice: "restore", p_text: "" } }, tk); }).then(function (x) { if (x.ok) { pane.textContent = ""; promptCoverage(); } }); }); k.appendChild(rb); }
              pc.appendChild(k); }); }
        }
        [["fact", "About your facts (" + d.facts.length + ")"], ["category", "No brand in the question (" + d.cats.length + ")"]].forEach(function (k) { var b = el("button", "segb", k[1]); b.type = "button"; b.setAttribute("aria-pressed", k[0] === kind ? "true" : "false"); b.addEventListener("click", function () { kind = k[0]; Array.prototype.forEach.call(seg.children, function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); paint(); }); seg.appendChild(b); });
        paint();
      });
    }
    function promptSources() {
      prompts("The websites the assistants gave as their sources when answering your questions. These are the pages that shape what an assistant says about you.", function (wrap, d) {
        var n = d.answers_with_sources || 0, mine = (d.sources || []).filter(function (s) { return d.domain && (s.host === d.domain || s.host.slice(-d.domain.length - 1) === "." + d.domain); });
        var p = panel(wrap, "Most used sources", "Counted over the " + num(n) + " answers that gave any source. A website counts once for each answer it appears in, however many of its pages were used.");
        if (d.domain && !mine.length) p.appendChild(el("p", "ckflag bad", d.domain + " is not among the 40 most used sources."));
        var KIND = { own: "Yours", competitor: "Another maker or brand", shop: "Shop, hire firm, directory or review site", official: "Official body or charity", news: "News, blog or publisher", social: "Social or video", other: "Other", "not sorted": "Not sorted yet" };
        if ((d.source_kinds || []).length) { var pk = el("div", "panel"); wrap.insertBefore(pk, p); pk.appendChild(el("h2", null, "What kind of websites the answers lean on")); pk.appendChild(el("p", "hint", "The share of the " + num(n) + " answers with sources that used at least one website of each kind. An answer can use several kinds, so the shares add up to more than 100%."));
          var tk2 = table(pk, ["Kind of website", "Answers that used one", "Share"]); d.source_kinds.forEach(function (s) { row(tk2, [KIND[s.kind] || s.kind, num(s.answers), n ? Math.round(100 * s.answers / n) + "%" : ""]); });
          pk.appendChild(el("p", "hint", "Each website is sorted by a model from its name alone, and not checked by a person. Read the shares as rough.")); }
        var tb = table(p, ["Website", "Kind", "Answers that used it", "Share of answers with sources", "Assistants"]);
        (d.sources || []).forEach(function (s) { var me2 = mine.indexOf(s) >= 0, nm = el("span"); nm.appendChild(el(me2 ? "b" : "span", null, s.host)); if (me2) nm.appendChild(el("span", "sig", "You"));
          row(tb, [nm, KIND[s.kind || "not sorted"] || s.kind, num(s.answers), n ? Math.round(100 * s.answers / n) + "%" : "", s.engines + " of " + d.live.length]); });
        p.appendChild(el("p", "hint", "Being a source is not the same as being recommended. An assistant can read your page and still name someone else. See Who is named."));
      });
    }
    function promptSaid() {
      prompts("How the assistants speak of you when they name you: whether you are the recommendation or only a mention, in what tone, and what they claim about you.", function (wrap, d) {
        var A = d.cat_answers || [], S = d.series || [];
        var p1 = panel(wrap, "How you are recommended", "From the " + num(A.length) + " answers to questions with no brand in them. Each assistant is its own row.");
        var tb = table(p1, ["Assistant", "Answers", "Named you", "Recommended you (one of several, or first)", "First or clearest recommendation"]);
        d.engs.forEach(function (e) { var set = A.filter(function (x) { return x.e === e; }), nm = set.filter(function (x) { return x.y; }).length;
          row(tb, [EN[e], String(set.length), of(nm, set.length), of(set.filter(function (x) { return x.y && (x.s === "top" || x.s === "shortlist"); }).length, set.length), of(set.filter(function (x) { return x.y && x.s === "top"; }).length, set.length)], [0, 0, set.length > 0 && nm === 0]); });
        var p2 = panel(wrap, "Tone, when you are named", "From every answer that named you or one of your products, including answers to questions about a product by name.");
        var tb2 = table(p2, ["Assistant", "Answers naming you", "Positive", "Mixed or negative", "Plain description"]);
        d.engs.forEach(function (e) { function sum(k) { return S.reduce(function (a, s) { return a + (s.engine === e ? s[k] || 0 : 0); }, 0); } var rd = sum("read");
          row(tb2, [EN[e], String(sum("named_all")), of(sum("pos"), rd), of(sum("mixed"), rd), of(rd - sum("pos") - sum("mixed"), rd)], [0, 0, 0, sum("mixed") > 0]); });
        var said = d.said || {};
        [["drawbacks", "Reservations given", "Why an answer that named you held back. These come first because they are what to answer on your own pages."], ["claims", "Claims to check", "What the answers state about you as fact. Check each against your facts before repeating it. A wrong one is worth a correction on your site."], ["praise", "Praised for", "What the answers give as reasons to choose you."]].forEach(function (k) {
          var list = said[k[0]] || [], p = panel(wrap, k[1], k[2]);
          if (!list.length) { p.appendChild(el("p", "hint", "Nothing of this kind was found in the answers so far.")); return; }
          var t3 = table(p, ["What was said", "Answers that said it"]); list.forEach(function (x) { row(t3, [x.text.charAt(0).toUpperCase() + x.text.slice(1), String(x.n)]); }); });
        wrap.appendChild(el("p", "hint", "Read by a model, one reading for each answer. This reader has not been measured against a person's reading, so treat the figures as a direction, not a count. Phrases are grouped by wording, so one point made two ways can show as two rows."));
      });
    }
    function promptBrands() {
      prompts("Who the assistants recommend when the question has no brand in it. These questions are written from what people are seen asking in public.", function (wrap, d) {
        var n = d.category_answers || 0, mine = 0; d.cats.forEach(function (q) { d.engs.forEach(function (e) { mine += (((q.cells || {})[e] || {}).named || 0); }); });
        var p = panel(wrap, "Names recommended", "Counted over the " + num(n) + " answers to the " + d.cats.length + " questions with no brand in them.");
        var KB = { maker: "Maker or brand", seller: "Shop or supplier" };
        var tb = table(p, ["Name", "Kind", "Answers that named it", "Named first"]);
        var you = el("span"); you.appendChild(el("b", null, c.name)); you.appendChild(el("span", "sig", "You")); row(tb, [you, "", mine + " of " + n, ""], [0, 0, mine === 0]);
        (d.brands || []).forEach(function (b) { row(tb, [b.name, KB[b.kind] || "", b.answers + " of " + n, b.first ? String(b.first) : ""]); });
        if (!(d.brands || []).length) p.appendChild(el("p", "hint", "No names have been read from these answers yet."));
        p.appendChild(el("p", "hint", "The names are read from each answer by a model, then spellings of one company are brought together and product ranges put under their maker where that is certain. With few questions, one answer moves a row a long way."));
        var A = d.cat_answers || [], who = "", rivals = [];
        function pick() { rivals = (d.brands || []).filter(function (b) { return b.name.toLowerCase().indexOf(c.name.toLowerCase().split(" ")[0]) < 0 && (!who || b.kind === who); }).slice(0, 6).map(function (b) { return b.name; }); }
        pick(); if (!A.length || !rivals.length) return;
        var p2 = panel(wrap, "Who is named, by topic", "Each row is a group of questions. Each cell is how many of that row's answers named the company. The six most named are shown beside you.");
        var seg = el("div", "seg"), holder = el("div"), by = "t"; p2.appendChild(seg); p2.appendChild(holder);
        function paint() {
          holder.textContent = ""; var keys = []; A.forEach(function (x) { var k = by === "t" ? (x.t || "not sorted yet") : x.e; if (keys.indexOf(k) < 0) keys.push(k); });
          if (by === "e") keys = d.engs.filter(function (e) { return keys.indexOf(e) >= 0; });
          var rows = keys.map(function (k) { var set = A.filter(function (x) { return (by === "t" ? (x.t || "not sorted yet") : x.e) === k; }); return { k: k, n: set.length, you: set.filter(function (x) { return x.y; }).length, c: rivals.map(function (nm) { return set.filter(function (x) { return (x.b || []).indexOf(nm) >= 0; }).length; }) }; });
          if (by === "t") rows.sort(function (a, b) { return b.n - a.n; });
          var tb = table(holder, [by === "t" ? "Topic" : "Assistant", "Answers", "You"].concat(rivals));
          rows.forEach(function (r) { var best = Math.max.apply(null, r.c), tr = row(tb, [by === "t" ? r.k.charAt(0).toUpperCase() + r.k.slice(1) : EN[r.k], String(r.n), r.you + " of " + r.n].concat(r.c.map(function (v) { return v ? v + " of " + r.n : "\u2013"; })), [0, 0, r.you === 0]);
            r.c.forEach(function (v, i) { if (v && v === best) tr.children[i + 3].className = "lead-cell"; }); });
          p2.appendChild(holder);
        }
        var seg2 = el("div", "seg"); p2.insertBefore(seg2, holder);
        [["", "Everyone"], ["maker", "Makers and brands"], ["seller", "Shops and suppliers"]].forEach(function (k) { var b = el("button", "segb", k[1]); b.type = "button"; b.setAttribute("aria-pressed", k[0] === who ? "true" : "false"); b.addEventListener("click", function () { who = k[0]; pick(); Array.prototype.forEach.call(seg2.children, function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); paint(); }); seg2.appendChild(b); });
        [["t", "By topic"], ["e", "By assistant"]].forEach(function (k) { var b = el("button", "segb", k[1]); b.type = "button"; b.setAttribute("aria-pressed", k[0] === by ? "true" : "false"); b.addEventListener("click", function () { by = k[0]; Array.prototype.forEach.call(seg.children, function (x) { x.setAttribute("aria-pressed", x === b ? "true" : "false"); }); paint(); }); seg.appendChild(b); });
        paint();
        p2.appendChild(el("p", "hint", "The most named company in a row is in bold. A topic with few answers is a thin reading: with 8 answers, one answer is 12 points. Counts are of answers, so a company named twice in one answer counts once."));
      });
    }

    // ---- Pain points and benefits: for each product, the problems customers have and what the product does about each.
    // The same pain points are what the forum tracker sorts conversations into, so this is the join between the two.
    function painPoints() {
      pane.appendChild(el("p", "lead", "The problems your customers describe, from two places. One list we wrote from your documents: what each product is said to solve, with the fact that shows it. The other comes from the conversations on your forum list: what people are seen asking, grouped into problems. Where the two meet, a problem on a product page is one people really have. You know your customers better than we do: confirm each one, put it in your own words, or tell us it is not a problem your customers have. The forum searches are written from both lists."));
      wordBar();
      var subs = el("div", "subtabs"), box = el("div"), tabP = el("button", "subtab", "By product"), tabT = el("button", "subtab", "By pain point"), tabH = el("button", "subtab", "Heard in conversations"), cur = route().sub === "by-pain-point" ? "theme" : route().sub === "heard" ? "heard" : "product", data = null;
      tabP.type = tabT.type = tabH.type = "button"; subs.appendChild(tabP); subs.appendChild(tabT); subs.appendChild(tabH); tabH.addEventListener("click", function () { show("heard"); }); pane.appendChild(subs); pane.appendChild(box); box.appendChild(el("p", "empty", "Loading\u2026"));
      function show(k, quiet) { cur = k; tabP.classList.toggle("on", k === "product"); tabT.classList.toggle("on", k === "theme"); tabH.classList.toggle("on", k === "heard"); if (!quiet) setRoute("pain-points-and-benefits", k === "theme" ? "by-pain-point" : k === "heard" ? "heard" : ""); if (data) draw(); }
      tabP.addEventListener("click", function () { show("product"); }); tabT.addEventListener("click", function () { show("theme"); });
      var SLAB = { confirmed: "Confirmed", reworded: "Reworded by you", rejected: "Not a problem our customers have" };
      function rpc(fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); }
      function pointRow(pt, lead, act) {
        var r = el("div", "ppt" + (pt.status === "rejected" ? " off" : "")), a = el("div", "ppain"), b = el("div", "pben", pt.benefit); if (lead) a.appendChild(el("span", "pwho", lead)); a.appendChild(el("b", null, pt.pain));
        var hp = pt.heard_id && data.heardBy[pt.heard_id];
        if (hp) { var hs = el("span", "pheard yes", "Heard in " + hp.n + (hp.n === 1 ? " conversation" : " conversations")); hs.title = "People are seen asking: " + hp.problem; a.appendChild(hs); }
        else if (pt.heard_checked_at) a.appendChild(el("span", "pheard", "From your documents only: not seen in a conversation yet"));
        if (pt.status !== "proposed") a.appendChild(el("span", "pstat " + pt.status, SLAB[pt.status] + (pt.on_word_of ? ", on the word of " + pt.on_word_of : "")));
        if (pt.status === "reworded" && pt.original_pain) a.appendChild(el("span", "hint pwas", "We had written: " + pt.original_pain));
        if (pt.status === "rejected" && pt.reason) a.appendChild(el("span", "hint pwas", "Reason given: " + pt.reason));
        r.appendChild(a); r.appendChild(b);
        if (act) {
          var bar = el("div", "pacts"), msg = el("span", "note");
          var send = function (choice, text) { if (choice !== "reset" && needWord()) return; r.classList.add("busy"); rpc("decide_product_point", { p_point: pt.id, p_choice: choice, p_text: text || "", p_on_word_of: word() }).then(function (x) {
            r.classList.remove("busy"); if (!x.ok) { msg.textContent = fail(x, "That could not be saved"); return; }
            if (choice === "reword") { pt.original_pain = pt.original_pain || pt.pain; pt.pain = text; } if (choice === "reset") { pt.pain = pt.original_pain || pt.pain; pt.original_pain = null; } pt.reason = choice === "reject" ? text : ""; pt.on_word_of = choice === "reset" ? "" : word(); pt.status = x.data; draw(); }); };
          var form = function (label, ph, choice, need) { bar.textContent = ""; var i = document.createElement("input"), ok = el("button", "btn small", "Save"), no = el("button", "linkish", "Cancel"); i.type = "text"; i.placeholder = ph; i.maxLength = 160; i.setAttribute("aria-label", label); if (choice === "reword") i.value = pt.pain;
            ok.type = no.type = "button"; ok.addEventListener("click", function () { var v = i.value.trim(); if (need && v.length < 8) { msg.textContent = "Write it as your customers would say it."; return; } send(choice, v); }); no.addEventListener("click", draw);
            bar.appendChild(i); bar.appendChild(ok); bar.appendChild(no); bar.appendChild(msg); i.focus(); };
          var mk = function (label, fn, cls) { var x = el("button", cls || "linkish", label); x.type = "button"; x.addEventListener("click", fn); bar.appendChild(x); };
          if (pt.status === "proposed") { mk("That is right", function () { send("confirm"); }); mk("Reword it", function () { form("The problem in your customers' words", "The problem in your customers' words", "reword", true); }); mk("Not a problem our customers have", function () { form("Why not (optional)", "Why not? (optional)", "reject", false); }); }
          else mk("Undo", function () { send("reset"); });
          bar.appendChild(msg); r.appendChild(bar);
        }
        return r;
      }
      function draw() {
        box.textContent = "";
        if (cur === "heard") { drawHeard(); return; }
        if (!data.points.length) { box.appendChild(el("p", "empty", "Nothing here yet. The list is written when the product pages are built.")); return; }
        if (cur === "product") {
          var find = document.createElement("input"), list = el("div"), by = {}, order = [], nd = data.points.filter(function (pt) { return pt.status !== "proposed"; }).length;
          box.appendChild(el("p", "hint", nd + " of " + data.points.length + " looked at by a person so far. A change shows on the product page and in the forum searches the next time they are rebuilt."));
          find.value = data.find || ""; find.addEventListener("input", function () { data.find = find.value; });
          find.type = "search"; find.placeholder = "Find a product"; find.className = "pfind"; find.setAttribute("aria-label", "Find a product"); box.appendChild(find); box.appendChild(list);
          data.points.forEach(function (pt) { var n = pt.entity ? pt.entity.name : "?"; if (!by[n]) { by[n] = { slug: pt.entity && pt.entity.slug, rows: [] }; order.push(n); } by[n].rows.push(pt); });
          order.sort(function (a, b) { return a.localeCompare(b); });
          var paint = function () { var q = find.value.trim().toLowerCase(); list.textContent = "";
            order.filter(function (n) { return !q || n.toLowerCase().indexOf(q) >= 0; }).forEach(function (n) {
              var card = el("div", "pcard"), top = el("div", "ptop"), go = el("a", "linkish", "Open the product page"); go.href = "#/product-pages/" + by[n].slug; top.appendChild(el("h3", null, n)); top.appendChild(go); card.appendChild(top);
              by[n].rows.forEach(function (pt) { var r = pointRow(pt, "", true), th = data.themes[pt.pain_point_id]; if (th) r.children[1].appendChild(el("span", "ptheme", "Forum theme: " + th.name)); card.appendChild(r); }); list.appendChild(card); });
            if (!list.children.length) list.appendChild(el("p", "empty", "No product matches.")); };
          find.addEventListener("input", paint); paint();
        } else {
          var counts = (data.tracker && data.tracker.by_theme) || {}, ids = Object.keys(data.themes).sort(function (a, b) { return (counts[data.themes[b].slug] || 0) - (counts[data.themes[a].slug] || 0); });
          box.appendChild(el("p", "notice", "Each pain point below is a theme the forum tracker sorts conversations into. The number is how many conversations on your forum list carry it. A pain point with conversations and no product is a gap: people are asking and nothing in your documents answers."));
          ids.forEach(function (id) { var th = data.themes[id], rows = data.points.filter(function (pt) { return pt.pain_point_id === id && pt.status !== "rejected"; }), card = el("div", "pcard"), top = el("div", "ptop"), n = counts[th.slug] || 0, prods = {};
            rows.forEach(function (pt) { if (pt.entity) prods[pt.entity.name] = 1; });
            top.appendChild(el("h3", null, th.name)); var hh = data.heard.filter(function (h) { return h.pain_point_id === id; });
            top.appendChild(el("span", "pnum", n + (n === 1 ? " conversation" : " conversations") + " \u00b7 " + hh.length + (hh.length === 1 ? " problem heard" : " problems heard") + " \u00b7 " + Object.keys(prods).length + (Object.keys(prods).length === 1 ? " product" : " products"))); card.appendChild(top);
            if (hh.length) card.appendChild(el("p", "hint", "Most heard: " + hh.slice(0, 3).map(function (h) { return h.problem + " (" + h.n + ")"; }).join("; ") + "."));
            if (!rows.length) card.appendChild(el("p", "hint", "No product has a fact that addresses this yet."));
            var more = rows.length > 6 ? el("details") : null; rows.forEach(function (pt, k) { var r = pointRow(pt, pt.entity ? pt.entity.name : ""); if (more && k >= 6) more.appendChild(r); else card.appendChild(r); });
            if (more) { more.insertBefore(el("summary", null, "Show " + (rows.length - 6) + " more"), more.firstChild); card.appendChild(more); } box.appendChild(card); });
          var loose = data.points.filter(function (pt) { return !pt.pain_point_id; }).length;
          box.appendChild(el("p", "hint", loose + " pain points on the product list fit none of these themes. They are candidates for new themes."));
        }
      }
      function drawHeard() {
        var H = data.heard, dt = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : ""; };
        if (!H.length) { box.appendChild(el("p", "empty", "Nothing heard yet. Problems are taken from the conversations on your forum list once a day.")); return; }
        var nc = H.reduce(function (t, h) { return t + h.n; }, 0), gap = H.filter(function (h) { return !h.products.length; }).length, once = H.filter(function (h) { return h.n === 1; }).length;
        box.appendChild(el("p", "notice", H.length + " different problems heard across " + nc + " conversations on your forum list. " + gap + " of them are answered by no product page yet: those are the gaps. " + once + " were heard only once, so read the count before giving one weight. The wording is ours, not a quotation."));
        var groups = {}, order = []; H.forEach(function (h) { var k = h.pain_point_id || ""; if (!groups[k]) { groups[k] = []; order.push(k); } groups[k].push(h); });
        var tot = function (k) { return groups[k].reduce(function (t, h) { return t + h.n; }, 0); }; order.sort(function (a, b) { return (a === "") - (b === "") || tot(b) - tot(a); });
        order.forEach(function (k) {
          var card = el("div", "pcard"), top = el("div", "ptop"), th = data.themes[k]; top.appendChild(el("h3", null, th ? th.name : "Under none of your pain points")); top.appendChild(el("span", "pnum", groups[k].length + (groups[k].length === 1 ? " problem" : " problems") + " \u00b7 " + tot(k) + " conversations")); card.appendChild(top);
          if (!th) card.appendChild(el("p", "hint", "People are asking these and they fit no pain point you have. One that keeps coming up may deserve a pain point of its own, which the forum searches will then follow."));
          var more = groups[k].length > 6 ? el("details") : null;
          groups[k].forEach(function (h, n) {
            var r = el("div", "ppt"), a = el("div", "ppain"), b = el("div", "pben"), bar = el("div", "pacts"), msg = el("span", "note");
            a.appendChild(el("b", null, h.problem)); a.appendChild(el("span", "pheard yes", h.n + (h.n === 1 ? " conversation" : " conversations") + (h.open ? ", " + h.open + " still open" : "") + (h.last_post ? ", latest " + dt(h.last_post) : "")));
            b.appendChild(el("span", h.products.length ? "hint" : "pgap", h.products.length ? "Answered on: " + h.products.slice(0, 6).join(", ") + (h.products.length > 6 ? " and " + (h.products.length - 6) + " more" : "") : "No product page answers this yet."));
            h.threads.forEach(function (t) { var l = el("a", "hlink", (t.title || t.url).slice(0, 110)); l.href = t.url; l.target = "_blank"; l.rel = "noopener noreferrer"; var w = el("span", "hthread"); w.appendChild(l); if (t.place) w.appendChild(el("span", "hint", " " + t.place)); b.appendChild(w); });
            var send = function (choice, text) { if (needWord()) return; r.classList.add("busy"); rpc("decide_heard_problem", { p_problem: h.id, p_choice: choice, p_text: text || "", p_on_word_of: word() }).then(function (x) { r.classList.remove("busy"); if (!x.ok) { msg.textContent = fail(x, "That could not be saved"); return; } reload(); }); };
            var form = function (ph, choice, need, val) { bar.textContent = ""; var i = document.createElement("input"), ok = el("button", "btn small", "Save"), no = el("button", "linkish", "Cancel"); i.type = "text"; i.placeholder = ph; i.maxLength = 120; i.setAttribute("aria-label", ph); i.value = val || ""; ok.type = no.type = "button";
              ok.addEventListener("click", function () { var v = i.value.trim(); if (need && v.length < 8) { msg.textContent = "Give it a name of at least 8 characters."; return; } send(choice, v); }); no.addEventListener("click", draw); bar.appendChild(i); bar.appendChild(ok); bar.appendChild(no); bar.appendChild(msg); i.focus(); };
            var mk = function (label, fn) { var x = el("button", "linkish", label); x.type = "button"; x.addEventListener("click", fn); bar.appendChild(x); };
            if (!th) mk("Make this a pain point", function () { form("Name of the new pain point", "adopt", true, h.problem.slice(0, 120)); });
            mk("Not a problem our customers have", function () { form("Why not? (optional)", "reject", false); }); bar.appendChild(msg);
            r.appendChild(a); r.appendChild(b); r.appendChild(bar); if (more && n >= 6) more.appendChild(r); else card.appendChild(r);
          });
          if (more) { more.insertBefore(el("summary", null, "Show " + (groups[k].length - 6) + " more"), more.firstChild); card.appendChild(more); } box.appendChild(card);
        });
      }
      function reload() {
      Promise.all([authed(function (tk) { return call("/rest/v1/product_point?select=id,pain,benefit,pain_point_id,position,status,original_pain,reason,on_word_of,heard_id,heard_checked_at,entity:entity_id(name,slug)&" + T + "&order=position&limit=3000", null, tk); }),
                   authed(function (tk) { return call("/rest/v1/pain_point?select=id,slug,name,coverage&" + T + "&merged_into=is.null&limit=200", null, tk); }),
                   authed(function (tk) { return call("/rest/v1/tenant?select=settings&id=eq." + c.id, null, tk); }), rpc("heard_problems", { p_tenant: c.id })]).then(function (r) {
        if (!box.isConnected) return; if (!r[0].ok) { box.textContent = ""; box.appendChild(el("p", "empty", "The list could not be loaded just now.")); return; }
        var themes = {}; (Array.isArray(r[1].data) ? r[1].data : []).forEach(function (t) { themes[t.id] = t; });
        var heard = r[3].ok && Array.isArray(r[3].data) ? r[3].data : [], hb = {}; heard.forEach(function (h) { hb[h.id] = h; });
        data = { find: data && data.find, points: Array.isArray(r[0].data) ? r[0].data : [], themes: themes, heard: heard, heardBy: hb, tracker: r[2].ok && r[2].data && r[2].data[0] && r[2].data[0].settings ? r[2].data[0].settings.tracker : null }; show(cur, true);
      }); }
      reload();
    }
    // ---- The forum list: conversations where someone at the company could add something useful. We never post.
    function forumList() {
      var dt = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "date not known"; };
      pane.appendChild(el("p", "lead", "Conversations on forums and Reddit where someone is asking about a problem your products address, and where a person at " + c.name + " could add something useful. Open one, reply there in your own name, then mark it here. We never post anything."));
      var subs = el("div", "subtabs"), tools = el("div", "ftools"), list = el("div"), rows = null, tabs4 = {}, cur = ({ replied: "replied", "not-relevant": "notrel", "filtered-out": "dropped" })[route().sub] || "todo", shown = 40;
      var selT = document.createElement("select"), selS = document.createElement("select"), find = document.createElement("input"), openOnly = document.createElement("input"), ol = el("label", "fcheck");
      [["todo", "To look at", ""], ["replied", "Replied", "replied"], ["notrel", "Marked not relevant", "not-relevant"], ["dropped", "Filtered out by us", "filtered-out"]].forEach(function (t) { var b = el("button", "subtab", t[1]), n = el("span", "count", ""); b.type = "button"; b.appendChild(n); b.n = n; b.addEventListener("click", function () { cur = t[0]; shown = 40; setRoute("forum-list", t[2]); draw(); }); tabs4[t[0]] = b; subs.appendChild(b); });
      selT.setAttribute("aria-label", "Pain point"); selS.setAttribute("aria-label", "Order"); [["rel", "Most worth a look first"], ["new", "Newest first"]].forEach(function (o) { var x = document.createElement("option"); x.value = o[0]; x.textContent = o[1]; selS.appendChild(x); });
      find.type = "search"; find.placeholder = "Search the list"; find.setAttribute("aria-label", "Search the list"); openOnly.type = "checkbox"; openOnly.checked = true; ol.appendChild(openOnly); ol.appendChild(document.createTextNode(" Still open only"));
      var ruleBox = el("div", "rulebox"); ruleBox.hidden = true;
      tools.appendChild(selT); tools.appendChild(selS); tools.appendChild(find); tools.appendChild(ol); pane.appendChild(subs); pane.appendChild(tools); pane.appendChild(ruleBox); pane.appendChild(list);
      function loadRules() {
        authed(function (tk) { return call("/rest/v1/relevance_rule?select=id,kind,value,why,marks_behind,would_remove,would_remove_commented&" + T + "&status=eq.proposed&order=created_at", null, tk); }).then(function (r) {
          ruleBox.textContent = ""; var rs = r.ok && Array.isArray(r.data) ? r.data : []; ruleBox.dataset.n = rs.length; ruleBox.hidden = !rs.length || cur !== "notrel"; if (!rs.length) return;
          ruleBox.appendChild(el("h3", null, "Rules we suggest from what you marked")); ruleBox.appendChild(el("p", "hint", "Each rule comes from several conversations you marked not relevant. Nothing is filtered by a rule until you accept it."));
          rs.forEach(function (x) {
            var k = el("div", "fthread"), acts = el("div", "facts"), msg = el("span", "note"), KIND2 = { community: "Leave out everything from " + x.value, pattern: "Leave out conversations that mention \u201c" + x.value + "\u201d", guidance: x.value };
            k.appendChild(el("p", "fq", KIND2[x.kind] || x.value)); k.appendChild(el("p", "fpain", x.why + " Based on " + x.marks_behind + " of your marks." + (x.kind !== "guidance" ? " It would remove " + x.would_remove + " conversations from the list" + (x.would_remove_commented ? ", " + x.would_remove_commented + " of them ones you replied to." : ".") : "")));
            if (canVerify()) [["Accept this rule", true], ["No, do not use it", false]].forEach(function (b) { var bt = el("button", b[1] ? "btn small" : "linkish", b[0]); bt.type = "button"; bt.addEventListener("click", function () { k.classList.add("busy"); authed(function (tk) { return call("/rest/v1/rpc/decide_rule", { method: "POST", body: { p_rule: x.id, p_accept: b[1] } }, tk); }).then(function (z) { k.classList.remove("busy"); if (!z.ok) { msg.textContent = fail(z, "That was not allowed"); msg.className = "note bad"; return; } loadRules(); }); }); acts.appendChild(bt); });
            acts.appendChild(msg); k.appendChild(acts); ruleBox.appendChild(k);
          });
        }).catch(function () {});
      }
      loadRules(); list.appendChild(el("p", "empty", "Loading\u2026"));
      [selT, selS, openOnly].forEach(function (x) { x.addEventListener("change", function () { shown = 40; draw(); }); }); find.addEventListener("input", function () { shown = 40; draw(); });
      function bucket(r) { return r.mark === "commented" ? "replied" : r.mark === "not_relevant" ? "notrel" : r.verdict === "drop" && r.mark !== "relevant" ? "dropped" : "todo"; }
      function rules(place) {
        var dlg = document.createElement("dialog"), bar = el("div", "dlg-bar"), x = el("button", "linkish", "Close"), body = el("div", "rulesbody"); dlg.className = "reader"; x.type = "button"; x.addEventListener("click", function () { dlg.close(); }); dlg.addEventListener("close", function () { dlg.remove(); });
        bar.appendChild(el("b", null, "Posting rules: " + place)); bar.appendChild(x); dlg.appendChild(bar); dlg.appendChild(body); body.appendChild(el("p", "empty", "Loading\u2026")); document.body.appendChild(dlg); dlg.showModal();
        Promise.all([authed(function (tk) { return call("/rest/v1/community?select=rules&" + T + "&place=eq." + encodeURIComponent(place) + "&limit=1", null, tk); }), authed(function (tk) { return call("/rest/v1/tenant?select=settings&id=eq." + c.id, null, tk); })]).then(function (r) {
          body.textContent = ""; var ru = r[0].ok && r[0].data && r[0].data[0] ? r[0].data[0].rules : null, g = r[1].ok && r[1].data && r[1].data[0] && r[1].data[0].settings && r[1].data[0].settings.tracker ? r[1].data[0].settings.tracker.guidelines : null;
          var sect = function (h, arr) { if (typeof arr === "string") arr = [arr]; if (!Array.isArray(arr) || !arr.length) return; body.appendChild(el("h3", null, h)); var ul = el("ul"); arr.forEach(function (t) { ul.appendChild(el("li", null, typeof t === "string" ? t : JSON.stringify(t))); }); body.appendChild(ul); };
          if (!ru) body.appendChild(el("p", "notice", "Nobody has read this forum's rules yet. Read them yourself before you post."));
          else { body.appendChild(el("p", "rhead", ru.headline || "")); sect("You must", ru.must); sect("You must not", ru.must_not); sect("Ask the moderators first", ru.ask_first); sect("What the rules do not say", ru.gaps);
            if (ru.sources && ru.sources.length) { body.appendChild(el("h3", null, "Read the rules yourself")); ru.sources.forEach(function (u) { var href = typeof u === "string" ? u : u.url; if (!/^https?:\/\//.test(href || "")) return; var a = el("a", null, href); a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer"; var p2 = el("p"); p2.appendChild(a); body.appendChild(p2); }); }
            body.appendChild(el("p", "hint", "Our summary, read " + (ru.read_on || "on an earlier date") + ". The forum's own page is what counts.")); }
          if (g && g.rules) { body.appendChild(el("h3", null, g.title || "Posting guidelines")); body.appendChild(el("p", null, g.intro || "")); g.rules.forEach(function (x2) { var p3 = el("p"); p3.appendChild(el("b", null, x2.head + ". ")); p3.appendChild(document.createTextNode(x2.body)); body.appendChild(p3); }); }
        });
      }
      // ---- A page we could not read: the person hands us what it says, pasted or sent from their own browser.
      var normUrl = function (u) { try { var a = new URL(u); return a.hostname.replace(/^www\./, "").toLowerCase() + a.pathname.replace(/\/+$/, ""); } catch (e) { return String(u || ""); } };
      var marklet = "javascript:(function(){var o='" + location.origin + "',m=document.querySelector('main,[role=main],article');if(!m||(m.innerText||'').length<500)m=document.body;var ds=[].slice.call(document.querySelectorAll('time[datetime]'),0,400).map(function(t){return t.getAttribute('datetime')}),d={vc:1,url:location.href,title:document.title,text:(m.innerText||'').slice(0,40000),dates:ds},w=window.open(o+'/#/forum-list','verocontext'),n=0,i=setInterval(function(){if(++n>60)clearInterval(i);try{w.postMessage(d,o)}catch(e){}},500);window.addEventListener('message',function(e){if(e.origin===o&&e.data&&e.data.vc==='got')clearInterval(i)})})();";
      function supply(r, sent) {
        var dlg = document.createElement("dialog"), bar = el("div", "dlg-bar"), x = el("button", "linkish", "Close"), body = el("div", "rulesbody"), note = el("p", "note", ""), ok = el("button", "btn small", sent ? "Add this to the conversation" : "Add it"), ta = document.createElement("textarea");
        dlg.className = "reader"; x.type = ok.type = "button"; x.addEventListener("click", function () { dlg.close(); }); dlg.addEventListener("close", function () { dlg.remove(); });
        bar.appendChild(el("b", null, "What the page says")); bar.appendChild(x); dlg.appendChild(bar); dlg.appendChild(body);
        if (!r) { body.appendChild(el("p", "notice", "That page is not a conversation on this company's list, so there is nothing to add it to.")); if (sent) body.appendChild(el("p", "hint", sent.url)); document.body.appendChild(dlg); dlg.showModal(); return; }
        body.appendChild(el("h3", null, r.title || r.url));
        if (sent) { body.appendChild(el("p", null, "Your browser sent us the text of this page. Check it is the conversation, then add it.")); var pre = el("p", "fq", sent.text.replace(/\s+/g, " ").slice(0, 700) + (sent.text.length > 700 ? "\u2026" : "")); body.appendChild(pre); }
        else { body.appendChild(el("p", null, "This forum turns automated readers away, so what we know comes from the search result. You can read it, because you are a normal visitor. Open the conversation, select the whole page (Ctrl+A), copy it (Ctrl+C) and paste it here."));
          ta.rows = 9; ta.style.width = "100%"; ta.setAttribute("aria-label", "The text of the page"); ta.placeholder = "Paste the page here"; body.appendChild(ta); }
        var acts2 = el("div", "docacts"); acts2.appendChild(ok); acts2.appendChild(note); body.appendChild(acts2);
        ok.addEventListener("click", function () { var text = sent ? sent.text : ta.value; if (text.trim().length < 300) { note.textContent = "That is too short to be the conversation. Copy the whole page."; return; } ok.disabled = true; note.textContent = "";
          authed(function (tk) { return call("/rest/v1/rpc/supply_thread_text", { method: "POST", body: { p_thread: r.id, p_text: text.slice(0, 40000), p_dates: sent && Array.isArray(sent.dates) ? sent.dates.filter(function (d) { return typeof d === "string"; }).slice(0, 400) : [] } }, tk); }).then(function (z) {
            ok.disabled = false; if (!z.ok) { note.textContent = fail(z, "That could not be added."); return; }
            r.basis = "page"; r.read_at = new Date().toISOString(); if (z.data && z.data.last_post) r.last_post = z.data.last_post; dlg.close(); draw(); }); });
        if (!sent) { body.appendChild(el("h3", null, "Faster: a button in your browser")); var bp = el("p"); bp.appendChild(sendBtn()); body.appendChild(bp); body.appendChild(el("p", "hint", "Drag this button to your bookmarks bar, once. Then, on any conversation from this list, click it: the page's text comes here and you confirm it. It sends only the page you are looking at, only when you click, and only to VeroContext.")); }
        document.body.appendChild(dlg); dlg.showModal();
      }
      if (window._vcRead) window.removeEventListener("message", window._vcRead);
      window._vcRead = function (e) { var d = e.data; if (!d || d.vc !== 1 || typeof d.url !== "string" || typeof d.text !== "string" || !/^https?:\/\//.test(e.origin)) return;
        try { e.source.postMessage({ vc: "got" }, e.origin); } catch (x) {}
        var key = d.url + "|" + d.text.length; if (window._vcLast === key || !list.isConnected) return; window._vcLast = key;
        var tries = 0, go = function () { if (!rows) { if (++tries < 40) setTimeout(go, 300); return; } var n = normUrl(d.url), hit = rows.filter(function (r) { var m = normUrl(r.url); return m === n || n.indexOf(m + "/") === 0 || m.indexOf(n + "/") === 0; })[0];
          supply(hit || null, { url: d.url, text: d.text.slice(0, 40000), dates: d.dates }); }; go(); };
      window.addEventListener("message", window._vcRead);
      function sendBtn() { var a = el("a", "vcsend"), im = document.createElement("img"); im.src = "/favicon.svg"; im.alt = ""; im.width = 20; im.height = 20; a.appendChild(im); a.appendChild(document.createTextNode("Send to VeroContext"));
        a.setAttribute("href", marklet); a.title = "Drag me to your bookmarks bar"; a.addEventListener("click", function (e) { e.preventDefault(); a.classList.add("nudge"); setTimeout(function () { a.classList.remove("nudge"); }, 600); }); return a; }
      (function () { var lead = pane.querySelector("p.lead"), box = el("div", "vcsendbox"), tx = el("div"); if (!lead) return;
        box.appendChild(sendBtn()); tx.appendChild(el("b", null, "Read a conversation for us, in one click. ")); tx.appendChild(document.createTextNode("Some forums turn automated readers away, so we only see the search result. Drag this button to your bookmarks bar once. Then, on any conversation from this list, click it and confirm: we sort it again from the full text."));
        box.appendChild(tx); lead.parentNode.insertBefore(box, lead.nextSibling); })();
      // ---- A draft reply, asked for by a person for one conversation. We write it from the company's accepted public facts; a person posts it.
      function reply(r) {
        var rpcR = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
        var dlg = document.createElement("dialog"), bar = el("div", "dlg-bar"), x = el("button", "linkish", "Close"), body = el("div", "rulesbody"), timer = null;
        dlg.className = "reader"; dlg.setAttribute("data-vc", "reply"); x.type = "button"; x.addEventListener("click", function () { dlg.close(); }); dlg.addEventListener("close", function () { clearTimeout(timer); dlg.remove(); });
        bar.appendChild(el("b", null, "Draft a reply")); bar.appendChild(x); dlg.appendChild(bar); dlg.appendChild(body); body.appendChild(el("p", "empty", "Loading\u2026")); document.body.appendChild(dlg); dlg.showModal();
        function load() { clearTimeout(timer); rpcR("reply_view", { p_thread: r.id }).then(function (z) { if (!dlg.isConnected) return; if (!z.ok) { body.textContent = ""; body.appendChild(el("p", "notice", fail(z, "That could not be loaded."))); return; } show(z.data); }); }
        function show(v) {
          body.textContent = ""; var ds = v.drafts || [], cur = ds[0] || null, t = el("a", null, r.title || r.url); t.href = r.url; t.target = "_blank"; t.rel = "noopener noreferrer";
          var hp = el("h3"); hp.appendChild(t); body.appendChild(hp); if (r.question) body.appendChild(el("p", "fq", r.question));
          body.appendChild(el("p", "hint", v.place + ": " + (v.stance === "prohibited" ? "this forum's rules do not allow a company to post." : v.headline || "nobody has read this forum's rules yet. Read them yourself before you post.")));
          if (cur && cur.state === "writing") { body.appendChild(el("p", "notice", "Writing the draft. This takes about a minute; you can close this and come back.")); timer = setTimeout(load, 4000); return; }
          if (cur && cur.state === "written") {
            var ta = document.createElement("textarea"), acts = el("div", "docacts"), note = el("span", "note", ""), posted = cur.status === "posted";
            ta.rows = 11; ta.style.width = "100%"; ta.value = cur.body; ta.setAttribute("aria-label", "The draft reply"); ta.setAttribute("data-vc", "reply-body"); ta.readOnly = posted || !v.may; body.appendChild(ta);
            body.appendChild(el("p", "hint", posted ? "Recorded as posted. It is kept as it was." : "A draft, written from your accepted facts. Read it against the conversation, change what you like, then post it yourself, in your own name. We never post anything." + (cur.names_products ? "" : " It names none of your products.") + (cur.with_disclosure ? "" : " It leaves out the line saying who you work for, because your company has already replied in this conversation.")));
            var btn = function (label, cls, fn) { var b = el("button", cls, label); b.type = "button"; b.addEventListener("click", fn); acts.appendChild(b); return b; };
            if (!posted && v.may) {
              btn("Copy", "btn small", function () { var done = function () { note.textContent = "Copied."; }; if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(ta.value).then(done, function () { ta.select(); note.textContent = "Select the text and copy it."; }); else { ta.select(); note.textContent = "Select the text and copy it."; } });
              btn("Save my changes", "btn small ghost", function () { note.textContent = ""; rpcR("reply_save", { p_draft: cur.id, p_body: ta.value }).then(function (z) { note.textContent = z.ok ? "Saved." : fail(z, "That could not be saved."); }); });
              if (v.may_post) btn("I have posted this", "btn small ghost", function () { note.textContent = ""; rpcR("reply_save", { p_draft: cur.id, p_body: ta.value }).then(function (z) { if (!z.ok) { note.textContent = fail(z, "That could not be saved."); return; } rpcR("reply_posted", { p_draft: cur.id }).then(function (y) { if (!y.ok) { note.textContent = fail(y, "That could not be recorded."); return; } r.mark = "commented"; dlg.close(); draw(); }); }); });
              btn("Discard", "linkish", function () { rpcR("reply_discard", { p_draft: cur.id }).then(function (z) { if (!z.ok) { note.textContent = fail(z, "That could not be discarded."); return; } load(); }); });
            }
            acts.appendChild(note); body.appendChild(acts);
            if (!v.may_post && !posted) body.appendChild(el("p", "hint", "Only a person at " + c.name + " can post a reply and mark it as posted."));
            if ((cur.facts || []).length) { body.appendChild(el("h3", null, "The facts it rests on")); var ul = el("ul"); cur.facts.forEach(function (f) { ul.appendChild(el("li", null, f)); }); body.appendChild(ul); }
            if (posted) return;
          }
          if (cur && (cur.state === "none" || cur.state === "failed")) body.appendChild(el("p", "notice", (cur.state === "none" ? "We did not write a draft: " : "The draft was not written: ") + (cur.reason || "no reason was recorded") + "."));
          if (!v.may) { body.appendChild(el("p", "hint", "Only a person at " + c.name + " who is allowed to engage, or its agency, can ask for a draft.")); return; }
          if (v.stance === "prohibited") return;
          body.appendChild(el("h3", null, cur && cur.state === "written" ? "Write it again" : "Ask for a draft"));
          var l1 = el("label", "fcheck"), names = document.createElement("input"), l2 = el("label", "fcheck"), keep = document.createElement("input"), go = el("button", "btn small", cur && cur.state === "written" ? "Write another draft" : "Write a draft"), gnote = el("span", "note", ""), ga = el("div", "docacts");
          names.type = keep.type = "checkbox"; names.checked = !!v.names_products; names.setAttribute("data-vc", "reply-names"); keep.setAttribute("data-vc", "reply-keep"); l1.style.display = l2.style.display = "block";
          l1.appendChild(names); l1.appendChild(document.createTextNode(" This reply may name our products")); l2.appendChild(keep); l2.appendChild(document.createTextNode(" Use this choice for every draft on " + v.place));
          body.appendChild(l1); body.appendChild(l2); body.appendChild(el("p", "hint", "Unless you tick the first box, a draft describes the kind of thing that helps and names no product, brand or company. No draft ever carries a web address."));
          if (v.first) { var dp = el("p", "hint", "It will open with: \u201c" + v.disclosure + "\u201d "), ed = el("button", "linkish", "Change this line"); ed.type = "button"; if (v.may_post) dp.appendChild(ed); body.appendChild(dp);
            ed.addEventListener("click", function () { var inp = document.createElement("input"), ok = el("button", "btn small", "Save"), en = el("span", "note", ""); inp.type = "text"; inp.maxLength = 300; inp.value = v.disclosure; inp.style.width = "100%"; inp.setAttribute("aria-label", "The line that says who you work for"); dp.textContent = ""; dp.appendChild(inp); dp.appendChild(ok); dp.appendChild(en); ok.type = "button";
              ok.addEventListener("click", function () { rpcR("reply_disclosure_set", { p_tenant: c.id, p_text: inp.value }).then(function (z) { if (!z.ok) { en.textContent = " " + fail(z, "That could not be saved."); return; } load(); }); }); }); }
          else body.appendChild(el("p", "hint", "Your company has already replied in this conversation, so the draft leaves out the line saying who you work for."));
          go.type = "button"; go.setAttribute("data-vc", "reply-go"); ga.appendChild(go); ga.appendChild(gnote); body.appendChild(ga);
          go.addEventListener("click", function () { go.disabled = true; gnote.textContent = ""; rpcR("reply_request", { p_thread: r.id, p_names_products: names.checked, p_remember: keep.checked }).then(function (z) { go.disabled = false; if (!z.ok) { gnote.textContent = fail(z, "That could not be asked for."); return; } if (z.data && z.data.ok === false) { gnote.textContent = z.data.message || "No draft can be written for this conversation."; return; } load(); }); });
        }
        load();
      }
      function card(r) {
        var k = el("div", "fthread"), h = el("a", "ftitle", r.title || r.url), meta = el("div", "fmeta"), q = el("button", "qmark", "?"), acts = el("div", "facts"), msg = el("span", "note");
        h.href = r.url; h.target = "_blank"; h.rel = "noopener noreferrer"; k.appendChild(h);
        meta.appendChild(el("span", null, r.place)); q.type = "button"; q.title = "Posting rules for " + r.place; q.setAttribute("aria-label", "Posting rules for " + r.place); q.addEventListener("click", function () { rules(r.place); }); meta.appendChild(q);
        meta.appendChild(el("span", null, "Last post " + dt(r.last_post))); meta.appendChild(el("span", "tag " + (r.closed || !r.last_post ? "quiet" : ""), r.closed ? "Closed or gone quiet" : r.last_post ? "Open" : "Date not known")); k.appendChild(meta);
        if (r.question) k.appendChild(el("p", "fq", r.question)); if (r.pain) { var pp2 = el("p", "fpain"); pp2.appendChild(el("b", null, "The difficulty behind it: ")); pp2.appendChild(document.createTextNode(r.pain)); k.appendChild(pp2); }
        var tags = el("div", "ftags"); if (r.theme) tags.appendChild(el("span", "chip", (r.theme_slug ? "" : "Possible new pain point: ") + r.theme)); (r.flags || []).forEach(function (f) { tags.appendChild(el("span", "chip hot", f.charAt(0).toUpperCase() + f.slice(1))); }); (r.products || []).forEach(function (n) { tags.appendChild(el("span", "chip", "Names " + n)); }); if (r.found_by) tags.appendChild(el("span", "chip dim", "Found by " + r.found_by)); k.appendChild(tags);
        if (r.read_at) k.appendChild(el("p", "hint", "Read in a person\u2019s browser on " + dt(r.read_at) + ". It is sorted again from the full text in the next morning run."));
        else if (r.basis === "snippet") { var nr = el("p", "hint", "We could not read this page ourselves, so this rests on the search result alone. "), nb = el("button", "linkish", "Add what the page says"); nb.type = "button"; nb.addEventListener("click", function () { supply(r); }); nr.appendChild(nb); k.appendChild(nr); }
        if (r.verdict === "drop" && r.mark !== "relevant") k.appendChild(el("p", "fdrop", "We filtered this out. " + r.drop_reason));
        if (r.mark === "not_relevant") k.appendChild(el("p", "fdrop", "Marked not relevant: " + r.mark_reason + (r.mark_note ? ". " + r.mark_note : "")));
        function save(status, reason, note) { k.classList.add("busy"); authed(function (tk) { return status ? call("/rest/v1/mark?on_conflict=tenant_id,thread_id", { method: "POST", prefer: "resolution=merge-duplicates,return=minimal", body: { tenant_id: c.id, thread_id: r.id, status: status, reason: reason || "", note: note || "", marked_by: me.uid } }, tk) : call("/rest/v1/mark?" + T + "&thread_id=eq." + r.id, { method: "DELETE" }, tk); }).then(function (x) {
          k.classList.remove("busy"); if (!x.ok) { msg.textContent = fail(x, "That could not be saved"); return; } r.mark = status || null; r.mark_reason = reason || ""; r.mark_note = note || ""; draw(); }); }
        var mk = function (label, fn, cls) { var b = el("button", cls || "btn small ghost", label); b.type = "button"; b.addEventListener("click", fn); acts.appendChild(b); return b; };
        if (r.mark) mk("Undo", function () { save(null); }, "linkish");
        else { if (r.verdict !== "drop") mk("Draft a reply", function () { reply(r); }, "btn small").setAttribute("data-vc", "reply-open");
          if (!asAgency) mk("I have replied", function () { save("commented"); }, "btn small ghost");
          if (r.verdict === "drop") mk("This is relevant: put it back", function () { save("relevant"); });
          else mk("Not relevant", function () { acts.textContent = ""; var sel = document.createElement("select"), note = document.createElement("input"), ok = el("button", "btn small", "Save"), no = el("button", "linkish", "Cancel"); sel.setAttribute("aria-label", "Reason");
            ["Wrong product", "Wrong audience", "Wrong country", "Too old or closed", "Not a real question", "Nothing we could add", "Other"].forEach(function (o) { var x = document.createElement("option"); x.textContent = o; sel.appendChild(x); }); note.type = "text"; note.placeholder = "Anything that would help us learn (optional)"; note.maxLength = 300; ok.type = no.type = "button";
            ok.addEventListener("click", function () { save("not_relevant", sel.value, note.value.trim()); }); no.addEventListener("click", draw); acts.appendChild(sel); acts.appendChild(note); acts.appendChild(ok); acts.appendChild(no); acts.appendChild(msg); }); }
        acts.appendChild(msg); k.appendChild(acts); return k;
      }
      function draw() { ruleBox.hidden = cur !== "notrel" || !Number(ruleBox.dataset.n);
        if (!rows) return; var q = find.value.trim().toLowerCase(), th = selT.value, n = { todo: 0, replied: 0, notrel: 0, dropped: 0 };
        var pool = rows.filter(function (r) { return (!openOnly.checked || !r.closed) && (!th || (th === "-" ? !r.theme_slug : r.theme_slug === th)) && (!q || (r.title + " " + r.question + " " + r.pain + " " + r.place).toLowerCase().indexOf(q) >= 0); });
        pool.forEach(function (r) { n[bucket(r)]++; }); Object.keys(tabs4).forEach(function (k2) { tabs4[k2].classList.toggle("on", k2 === cur); tabs4[k2].n.textContent = n[k2]; });
        var mine = pool.filter(function (r) { return bucket(r) === cur; });
        if (selS.value === "rel") mine.sort(function (a, b) { return (a.closed - b.closed) || ((b.flags || []).length - (a.flags || []).length) || String(b.last_post || "").localeCompare(String(a.last_post || "")); }); else mine.sort(function (a, b) { return String(b.last_post || "").localeCompare(String(a.last_post || "")); });
        list.textContent = ""; if (!mine.length) { list.appendChild(el("p", "empty", cur === "todo" ? "Nothing to look at with these filters." : "Nothing here.")); return; }
        mine.slice(0, shown).forEach(function (r) { list.appendChild(card(r)); });
        if (mine.length > shown) { var more = el("button", "btn ghost", "Show 40 more of " + (mine.length - shown)); more.type = "button"; more.style.marginTop = "14px"; more.addEventListener("click", function () { shown += 40; draw(); }); list.appendChild(more); }
      }
      authed(function (tk) { return call("/rest/v1/rpc/forum_list", { method: "POST", body: { p_tenant: c.id } }, tk); }).then(function (r) {
        if (!list.isConnected) return; if (!r.ok) { list.textContent = ""; list.appendChild(el("p", "empty", "The list could not be loaded just now.")); return; }
        rows = Array.isArray(r.data) ? r.data : []; var seen = {}, opts = [["", "Every pain point"]]; rows.forEach(function (x) { if (x.theme_slug && !seen[x.theme_slug]) { seen[x.theme_slug] = 1; opts.push([x.theme_slug, x.theme]); } });
        opts.sort(function (a, b) { return a[0] === "" ? -1 : b[0] === "" ? 1 : a[1].localeCompare(b[1]); }); opts.push(["-", "Fits no pain point yet"]); opts.forEach(function (o) { var x = document.createElement("option"); x.value = o[0]; x.textContent = o[1]; selT.appendChild(x); }); draw();
      });
    }
    // ---- How the forum list is made: every input and every filter, in the order they are applied, with the counts.
    // ---- Set-up: the tracker's settings, proposed from the company's own documents and accepted by a person.
    function linePicker(host) {
      var rpcL = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var own = function (path, body) { return authed(function (tk) { return call(path, { method: "POST", body: body, own: true }, tk); }); };
      var name = function (k) { var s = String(k).replace(/_/g, " "); return s.charAt(0).toUpperCase() + s.slice(1); };
      var money = function (cents, cur) { return (String(cur).toLowerCase() === "usd" ? "$" : String(cur).toUpperCase() + " ") + (cents / 100).toFixed(2); };
      var day = function (t) { return new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "long" }); };
      var pl = function (n) { return n + " product line" + (n === 1 ? "" : "s"); };
      var p = el("div", "panel"); p.id = "vc-line-picker"; host.appendChild(p);
      function draw(d, said) {
        p.textContent = ""; p.appendChild(el("h2", null, "Product lines followed in depth"));
        if (said && /^Added and paid/.test(said)) { p.style.pointerEvents = "none"; p.setAttribute("data-vc-picker-settle", "1"); setTimeout(function () { p.style.pointerEvents = ""; p.removeAttribute("data-vc-picker-settle"); }, 2000); }
        var lines = d.lines || [], msg = el("p", "note", said || "");
        p.appendChild(el("p", "hint", "Every company gets the weekly check of what AI assistants say about it. A product line followed in depth gets its own, much larger set of questions" + (d.answers_month ? ", about " + d.answers_month + " answers a month," : "") + " so you can see how that product line is described over time and who is named beside it."));
        if (!lines.length) { p.appendChild(el("p", "empty", "Your product lines appear here once the first step of set-up, what you sell, has been accepted.")); return; }
        p.appendChild(el("p", null, d.limit ? "Your plan follows " + pl(d.limit) + " in depth. " + d.used + " chosen." : "Your plan does not yet include a product line followed in depth."));
        if (d.billed_to !== "nobody" && d.pays && d.room > 0) {
          var add = el("button", "btn small", "Add product lines to your subscription"); add.type = "button"; add.id = "vc-cart-open"; add.disabled = !d.can_buy; p.appendChild(add);
          p.appendChild(el("p", "hint", d.can_buy ? "A paid addition. You choose how many and see the price before anything is charged. You choose which product lines afterwards, below." : "The plan cannot be added to just now: the subscription must be active, paid up and not set to end. See Billing."));
          add.addEventListener("click", function () { cart(d); });
        }
        if (d.limit && d.room === 0) p.appendChild(el("p", "hint", "Every product line you have is followed in depth, so there is nothing more to add. When a new product line is accepted at Set-up, it can be added here."));
        if (d.unpaid && d.unpaid.pay_url) {
          var up = el("p", "note", "A payment for an addition" + (d.unpaid["for"] ? " (" + d.unpaid["for"] + ")" : "") + " did not go through on " + day(d.unpaid.at) + ". Nothing was added. If you still want it, complete the payment on Stripe's invoice page. If not, there is nothing to do and nothing is owed. "); up.id = "vc-upgrade-unpaid";
          var ua = el("a", "btn small", "Open Stripe's invoice page"); ua.href = d.unpaid.pay_url; ua.rel = "noopener"; ua.target = "_blank"; up.appendChild(ua); p.appendChild(up);
        }
        p.appendChild(el("h2", null, "Which product lines"));
        var list = el("div", "people");
        lines.forEach(function (l) {
          var row = el("label", "sfield"), cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = !!l.deep; cb.disabled = !d.may; cb.setAttribute("data-line", l.key);
          row.style.display = "table"; row.appendChild(cb); row.appendChild(document.createTextNode(" " + name(l.key)));
          if (l.deep && l.starts_on && new Date(l.starts_on) > new Date()) row.appendChild(el("span", "hint", " Starts at the monthly run on " + day(l.starts_on) + "."));
          else if (!l.deep && l.was) row.appendChild(el("span", "hint", " Followed until " + day(l.was) + ". Its history is kept."));
          cb.addEventListener("change", function () {
            msg.textContent = "";
            if (cb.checked && d.used >= d.limit) {                 // ticking never buys anything
              cb.checked = false;
              var holds = d.limit ? "Your plan follows " + pl(d.limit) + " in depth and " + (d.used === 1 ? "1 is" : d.used + " are") + " already chosen. " : "Your plan does not yet include a product line followed in depth. ";
              msg.textContent = holds + (d.billed_to === "nobody" ? "Ask us to add one." : !d.pays ? "Ask " + (d.billed_to === "agency" ? "your agency" : "an admin of " + c.name) + " to add one to the subscription." : (d.limit ? "Untick one, or use " : "Use ") + "\"Add product lines to your subscription\" above.");
              return; }
            cb.disabled = true;
            rpcL("set_deep_line", { p_tenant: c.id, p_line: l.key, p_on: cb.checked }).then(function (r) {
              if (!r.ok || !r.data) { cb.disabled = false; cb.checked = !cb.checked; msg.textContent = fail(r, "That could not be saved."); return; }
              draw(r.data, cb.checked ? "" : name(l.key) + " is no longer followed in depth. What was gathered is kept. A product line you tick in its place starts at the next monthly run, because a trend needs the same questions asked over time."); });
          });
          list.appendChild(row);
        });
        p.appendChild(list); p.appendChild(msg);
        if (!d.may) p.appendChild(el("p", "hint", "An admin of " + c.name + " chooses the product lines."));
      }
      // The cart: how many, then Stripe's price for that many, then an acknowledgement, then one payment.
      function cart(d) {
        var dlg = document.createElement("dialog"); dlg.className = "vcbuy"; dlg.id = "vc-upgrade-dialog";
        var shut = function () { try { dlg.close(); } catch (e) {} dlg.remove(); };
        var busy = false, after = null;                      // after: what to do when a result screen is closed
        dlg.addEventListener("cancel", function (e) { if (busy) { e.preventDefault(); return; } setTimeout(function () { dlg.remove(); if (after) after(); }, 0); });
        dlg.addEventListener("close", function () { if (busy && dlg.isConnected) dlg.showModal(); });   // a browser may close on Escape without asking: while a payment is in hand, open again
        function stage(kind, title, text, link) {
          dlg.textContent = ""; dlg.style.textAlign = "center"; dlg.style.outline = "none"; dlg.setAttribute("data-vc-pay-state", kind);
          var box = el("div"); box.id = "vc-pay-state"; box.setAttribute("role", "status"); box.setAttribute("aria-live", "assertive");
          if (kind !== "processing") {
            var ring = el("div", null, kind === "paid" ? "\u2713" : "\u2715"); ring.setAttribute("aria-hidden", "true");
            ring.style.cssText = "width:112px;height:112px;border-radius:50%;margin:10px auto 18px;display:grid;place-items:center;color:#fff;font:700 62px/1 system-ui,sans-serif;background:" + (kind === "paid" ? "#1E8E4E" : "#C0392B");
            box.appendChild(ring);
          }
          box.appendChild(el("h2", null, title)); if (text) box.appendChild(el("p", null, text));
          if (link) { var a = el("a", "btn", "Open Stripe's invoice page"); a.href = link; a.rel = "noopener"; a.target = "_blank"; a.id = "vc-pay-invoice"; box.appendChild(a); }
          dlg.appendChild(box);
          if (kind === "failed") {
            var x = el("button", null, "\u2715"); x.type = "button"; x.id = "vc-pay-close"; x.setAttribute("aria-label", "Close"); x.title = "Close";
            x.style.cssText = "position:absolute;top:8px;right:10px;border:0;background:none;font:400 18px/1 system-ui,sans-serif;color:#607287;cursor:pointer;padding:6px";
            x.addEventListener("click", function () { shut(); if (after) after(); }); dlg.appendChild(x); x.focus();
          }
        }
        function head(t) { dlg.textContent = ""; dlg.appendChild(el("div", "kicker", "A paid addition to your subscription")); dlg.appendChild(el("h2", null, t)); }
        function bar(left, right) { var b = el("div"); b.style.display = "flex"; b.style.justifyContent = "space-between"; b.style.marginTop = "18px"; b.appendChild(left); b.appendChild(right); dlg.appendChild(b); }
        function howMany(n0, note) {
          head("Add product lines to follow in depth");
          dlg.appendChild(el("p", null, "This adds to the subscription of " + c.name + ". Nothing is charged on this screen."));
          var lab = el("label", "sfield"), inp = document.createElement("input"); inp.type = "number"; inp.min = "1"; inp.max = String(d.room); inp.step = "1"; inp.value = String(n0 || 1); inp.id = "vc-cart-n"; inp.style.width = "6em"; inp.style.marginLeft = "10px";
          lab.appendChild(el("b", null, "How many product lines do you want to add?")); lab.appendChild(inp); dlg.appendChild(lab);
          dlg.appendChild(el("p", "hint", "Your plan follows " + pl(d.limit) + " in depth now. You have " + pl(d.room) + " not yet covered, so you can add up to " + d.room + ". You choose which ones after paying."));
          var no = el("button", "btn ghost", "Cancel, add nothing"), next = el("button", "btn", "See the price"), dm = el("p", "note", note || ""); no.type = next.type = "button"; no.id = "vc-upgrade-cancel"; next.id = "vc-upgrade-see";
          no.addEventListener("click", shut);
          next.addEventListener("click", function () {
            var n = Number(inp.value);
            if (!Number.isInteger(n) || n < 1 || n > d.room) { dm.textContent = "Enter a whole number from 1 to " + d.room + "."; return; }
            next.disabled = true; dm.textContent = "Asking Stripe for the price\u2026";
            own("/api/billing/upgrade", { tenant_id: c.id, add: n }).then(function (x) {
              if (!x.ok || !x.data || !x.data.op) { next.disabled = false; dm.textContent = (x.data && x.data.message) || "The price could not be fetched. Nothing was charged."; return; }
              review(x.data); });
          });
          bar(no, next); dlg.appendChild(dm); inp.focus(); inp.select();
        }
        function review(q) {
          head("Add " + pl(q.add) + " to follow in depth?");
          dlg.appendChild(el("p", null, "This adds to the subscription of " + c.name + ". Nothing has been charged yet."));
          var tb = el("table", "spec"), made = []; if (q.packs) made.push(q.packs + " pack" + (q.packs === 1 ? "" : "s") + " of three"); if (q.singles) made.push(q.singles + " single");
          [["You are adding", pl(q.add) + " followed in depth" + (q.packs ? " (" + made.join(" and ") + ")" : "")],
           ["Added to the subscription", money(q.monthly, q.currency) + " a month" + (d.period_end ? ", from the next payment on " + day(d.period_end) : "")],
           ["Charged today, to the card on file", money(q.due_today, q.currency) + ", for the rest of this period"],
           ["What you get", (d.answers_month ? "About " + d.answers_month + " answers a month for each product line" : "A much larger set of questions for each product line") + ", starting when you choose which"],
           ["Product lines followed in depth after this", String(d.limit + q.add)]].forEach(function (r) { var tr = el("tr"); tr.appendChild(el("th", null, r[0])); tr.appendChild(el("td", null, r[1])); tb.appendChild(tr); });
          dlg.appendChild(tb);
          dlg.appendChild(el("p", "hint", "To remove them later, tell us. They then stop at the end of the month you have paid for. A payment already made is not refunded."));
          var lab = el("label", "sfield"), ack = document.createElement("input"); ack.type = "checkbox"; ack.id = "vc-upgrade-ack"; lab.style.display = "table"; lab.appendChild(ack);
          lab.appendChild(document.createTextNode(" I am adding " + money(q.monthly, q.currency) + " a month to this subscription and paying " + money(q.due_today, q.currency) + " today.")); dlg.appendChild(lab);
          var left = el("div"), no = el("button", "btn ghost", "Cancel, add nothing"), back = el("button", "btn ghost", "Change the number"), yes = el("button", "btn", "Pay " + money(q.due_today, q.currency) + " and add " + pl(q.add)), dm = el("p", "note");
          no.type = back.type = yes.type = "button"; yes.id = "vc-upgrade-confirm"; no.id = "vc-upgrade-cancel"; back.id = "vc-cart-back"; back.style.marginLeft = "8px"; yes.disabled = true; left.appendChild(no); left.appendChild(back);
          ack.addEventListener("change", function () { yes.disabled = !ack.checked; });
          no.addEventListener("click", shut); back.addEventListener("click", function () { howMany(q.add); });
          yes.addEventListener("click", function () {
            if (!ack.checked) return;
            yes.disabled = no.disabled = back.disabled = ack.disabled = true; busy = true;
            stage("processing", "Processing\u2026", "Taking the payment. Please keep this page open.");
            own("/api/billing/upgrade/confirm", { op: q.op, ack: true, due: q.due_today, monthly: q.monthly }).then(function (y) {
              var good = !!(y.ok && y.data && y.data.ok), fresh = null;
              var text = good ? "Added and paid. " + money(q.due_today, q.currency) + " was charged today and " + money(q.monthly, q.currency) + " a month is added to the subscription. It is listed on Billing. Now tick the product lines to follow." : (y.data && y.data.message) || "Nothing was added and nothing was charged.";
              var back2 = function () { after = null; if (fresh) draw(fresh, text); else rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (r.ok && r.data) draw(r.data, text); }); };
              rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (r.ok && r.data) fresh = r.data; });
              busy = false;
              if (good) { stage("paid", "Paid", pl(q.add) + " added to your subscription."); busy = true; setTimeout(function () { busy = false; shut(); back2(); }, 2000); }
              else { after = back2; var un = !!(y.data && y.data.unpaid); stage("failed", un ? "The payment did not go through" : "Nothing was added", un ? "Nothing has been added. If you still want it, complete the payment on Stripe's invoice page." : text, y.data && y.data.pay_url); }
            });
          });
          bar(left, yes); dlg.appendChild(dm); no.focus();
        }
        document.body.appendChild(dlg); howMany(1); dlg.showModal();
      }
      rpcL("line_picker", { p_tenant: c.id }).then(function (r) { if (!p.isConnected) return; if (!r.ok || !r.data) { p.appendChild(el("p", "empty", fail(r, "The product lines could not be loaded."))); return; } draw(r.data); if (route().sub === "lines") setTimeout(function () { p.scrollIntoView({ block: "start" }); }, 600); });
    }
    function setupPage() {
      pane.appendChild(el("p", "lead", "What the forum tracker listens for: what you sell, the words that mark a conversation as yours, the problems your customers have, the searches, and the places to look. We write each one from your own documents. You correct it and accept it. Nothing we propose is used until you accept it."));
      wordBar();
      var box = el("div"); pane.appendChild(box); box.appendChild(el("p", "empty", "Loading\u2026")); var timer = null;
      var rpc = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var CN = { GB: "United Kingdom", IE: "Ireland", US: "United States", CA: "Canada", AU: "Australia", NZ: "New Zealand" };
      var when = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : ""; };
      var lines = function (ta) { return ta.value.split("\n").map(function (x) { return x.trim(); }).filter(Boolean); };
      function area(label, hint, rows, val) { var w = el("label", "sfield"), t = document.createElement("textarea"); w.appendChild(el("b", null, label)); if (hint) w.appendChild(el("span", "hint", hint)); t.rows = rows; t.value = val; w.appendChild(t); w.ta = t; return w; }
      function load() {
        rpc("setup_status", { p_tenant: c.id }).then(function (r) {
          if (!box.isConnected) return; if (timer) { clearTimeout(timer); timer = null; } box.textContent = "";
          var d = r.ok && r.data; if (!d) { box.appendChild(el("p", "empty", fail(r, "Set-up could not be loaded."))); return; }
          var S = d.steps || {}, may = d.may, msg = el("p", "note", "");
          var go = function (fn, args, b, after) { if (b) b.disabled = true; msg.textContent = ""; rpc(fn, args).then(function (x) { if (b) b.disabled = false; if (!x.ok) { msg.textContent = fail(x, "That could not be done."); msg.scrollIntoView({ block: "nearest" }); return; } if (after) after(x.data); load(); }); };
          var btn = function (into, label, fn, cls) { var b = el("button", cls || "btn small", label); b.type = "button"; b.disabled = !may; b.addEventListener("click", function () { fn(b); }); into.appendChild(b); return b; };
          var card = function (n, title, st) { var k = el("div", "panel sstep"), top = el("div", "exttop"); top.appendChild(el("h2", null, n + ". " + title));
            var lab = !st ? "Not started" : st.state === "working" ? "Being written" : st.state === "proposed" ? "Waiting for you" : st.state === "accepted" ? "Accepted" + (st.decided_at ? " " + when(st.decided_at) : "") : "Not started";
            top.appendChild(el("span", "jstate " + (st && st.state === "accepted" ? "done" : st && st.state === "proposed" ? "failed" : ""), lab)); k.appendChild(top); box.appendChild(k); return k; };
          // country, and what there is to work from
          var head = el("div", "panel sstep"), sel = document.createElement("select"), row = el("p", "srow"); head.appendChild(el("h2", null, "Country"));
          Object.keys(CN).forEach(function (k) { var o = document.createElement("option"); o.value = k; o.textContent = CN[k]; o.selected = k === d.country; sel.appendChild(o); }); sel.setAttribute("aria-label", "Country"); sel.disabled = !may;
          row.appendChild(sel); btn(row, "Save", function (b) { go("set_country", { p_tenant: c.id, p_country: sel.value }, b); }, "btn small ghost"); head.appendChild(row);
          head.appendChild(el("p", "hint", "Searches are run as if from this country, and the sorting asks whether the person writing is there. English only for now."));
          head.appendChild(el("p", "hint", "To work from: " + d.products + " products and " + d.facts + " facts that stand. In use now: " + d.pain_points + " pain points, " + d.searches + " searches, " + d.places + " places."));
          if (!may) head.appendChild(el("p", "notice", "Only an admin can change set-up. You can read it."));
          if (d.failed && !d.working) head.appendChild(el("p", "ckflag bad", "The last step failed: " + d.failed));
          box.appendChild(head); box.appendChild(msg);
          // 1 profile
          var p1 = S.profile, k1 = card(1, "What you sell and the words that mark your field", p1);
          if (!p1 || p1.state === "waiting") { k1.appendChild(el("p", null, "We read your products and facts and write: one line on what you sell, your product families, the names to listen for, the topics people search by, and the filter words.")); btn(k1, "Write the profile", function (b) { go("start_setup", { p_tenant: c.id, p_step: "profile" }, b); }); }
          else if (p1.state === "working") k1.appendChild(el("p", "hint", "Being written. This takes under a minute."));
          else { var P = p1.proposal || {}; if (p1.note) k1.appendChild(el("p", "hint", p1.note));
            var fDesc = area("What you sell, in one line", "Used to tell the sorting what kind of company this is.", 2, P.describes || ""), fFam = area("Product families", "One per line. Each conversation is filed under one.", 5, (P.families || []).join("\n")),
                fBrand = area("Your brand names", "One per line. We also search each forum for these, which costs more than a plain search, so keep only real brands.", 3, (P.names || []).filter(function (n) { return n.kind === "own_brand"; }).map(function (n) { return n.name; }).join("\n")),
                fProd = area("Product names to listen for", "One product per line: the name, then the other ways people write it, separated by |. Taken from your product list.", 8, (P.names || []).filter(function (n) { return n.kind !== "own_brand"; }).map(function (n) { return [n.name].concat((n.aliases || []).filter(function (a) { return a !== n.name; })).join(" | "); }).join("\n")),
                fTop = area("Topics", "One per line. The kinds of product or need, as people type them. Each is searched inside every place you follow.", 8, (P.topics || []).join("\n")),
                fWords = area("Filter words", "One per line. A conversation containing none of these is left out before anything is read, so add a word rather than risk missing conversations.", 12, (P.filter_words || []).join("\n"));
            [fDesc, fFam, fBrand, fProd, fTop, fWords].forEach(function (f) { f.ta.disabled = !may; k1.appendChild(f); });
            var acts = el("div", "docacts"); k1.appendChild(acts);
            btn(acts, p1.state === "accepted" ? "Save changes" : "Accept the profile", function (b) { if (needWord()) return;
              var names = lines(fBrand.ta).map(function (n) { return { name: n, kind: "own_brand", aliases: [n] }; }).concat(lines(fProd.ta).map(function (l) { var a = l.split("|").map(function (x) { return x.trim(); }).filter(Boolean); return { name: a[0], kind: "own_product", aliases: a }; }));
              go("accept_setup", { p_tenant: c.id, p_step: "profile", p_proposal: { describes: fDesc.ta.value.trim(), region: P.region || "", families: lines(fFam.ta), names: names, topics: lines(fTop.ta), filter_words: lines(fWords.ta) }, p_on_word_of: word() }, b); });
            btn(acts, "Write it again", function (b) { go("start_setup", { p_tenant: c.id, p_step: "profile" }, b); }, "btn small ghost"); }
          // 2 pain points
          var p2 = S.pain_points, k2 = card(2, "The problems your customers have", p2), done1 = p1 && p1.state === "accepted";
          if (!done1) k2.appendChild(el("p", "hint", "Accept step 1 first."));
          else if (!p2 || p2.state === "waiting") { k2.appendChild(el("p", null, "Each pain point is a topic a forum thread could be about. The tracker sorts every conversation under one, and the searches are written from them.")); btn(k2, "Propose pain points", function (b) { go("start_setup", { p_tenant: c.id, p_step: "pain_points" }, b); }); }
          else if (p2.state === "working") k2.appendChild(el("p", "hint", "Being written. This takes under a minute."));
          else { if (p2.note) k2.appendChild(el("p", "hint", p2.note)); var its = (p2.proposal || {}).items || [], boxes = [];
            if (p2.state === "accepted") k2.appendChild(el("p", null, d.pain_points + " pain points are followed. See them under Pain points and benefits."));
            else { if (!its.length) k2.appendChild(el("p", "hint", "Nothing new to propose beside the pain points you already follow."));
              its.forEach(function (it) { var w = el("label", "scheck"), cb = document.createElement("input"), nm = document.createElement("input"); cb.type = "checkbox"; cb.checked = true; cb.disabled = !may; nm.type = "text"; nm.value = it.name; nm.maxLength = 120; nm.disabled = !may; nm.setAttribute("aria-label", "Pain point"); w.appendChild(cb); w.appendChild(nm); if (it.description) w.appendChild(el("span", "hint", it.description)); k2.appendChild(w); boxes.push([cb, nm, it]); }); }
            var a2 = el("div", "docacts"); k2.appendChild(a2);
            if (p2.state !== "accepted" && its.length) btn(a2, "Accept the ticked ones", function (b) { if (needWord()) return; go("accept_setup", { p_tenant: c.id, p_step: "pain_points", p_proposal: { items: boxes.filter(function (x) { return x[0].checked && x[1].value.trim().length >= 8; }).map(function (x) { return { name: x[1].value.trim(), description: x[2].description || "" }; }) }, p_on_word_of: word() }, b); });
            btn(a2, p2.state === "accepted" ? "Propose more" : "Write them again", function (b) { go("start_setup", { p_tenant: c.id, p_step: "pain_points" }, b); }, "btn small ghost"); }
          // 3 searches
          var p3 = S.searches, k3 = card(3, "The searches", p3);
          if (!d.pain_points) k3.appendChild(el("p", "hint", "Written once you follow at least one pain point."));
          else if (p3 && p3.state === "working") k3.appendChild(el("p", "hint", "Being written. This takes about a minute."));
          else { var q = (p3 && p3.proposal) || {}; k3.appendChild(el("p", null, d.searches + " searches are kept. They are what one of your customers would type when they have one of your pain points. No brand or product name goes into them."));
            if ((q.sample || []).length) { var ul = el("ul", "slist"); q.sample.forEach(function (x) { ul.appendChild(el("li", null, x)); }); k3.appendChild(ul); k3.appendChild(el("p", "hint", "A sample of " + q.sample.length + ". The full list is under How the list is made.")); }
            var a3 = el("div", "docacts"); k3.appendChild(a3); if (done1) btn(a3, d.searches ? "Write them again" : "Write the searches", function (b) { go("start_setup", { p_tenant: c.id, p_step: "searches" }, b); }, "btn small ghost"); }
          // 4 places
          var p4 = S.places, k4 = card(4, "The places to look", p4), est = ((S.searches && S.searches.proposal && S.searches.proposal.est_usd) || 0);
          if (!d.searches) k4.appendChild(el("p", "hint", "Found once the searches are written."));
          else if (p4 && p4.state === "working") k4.appendChild(el("p", "hint", "The searches are running, then every result is read and sorted. This takes 20 to 40 minutes. You can leave this page."));
          else { k4.appendChild(el("p", null, "We run the searches, sort what comes back, and propose the forums and subreddits where on-topic conversations were actually found. You choose which to follow. For each one you follow we then read its posting rules."));
            var hs = (p4 && p4.proposal && p4.proposal.hosts) || [], sr = (p4 && p4.proposal && p4.proposal.subreddits) || [], hb = [], sb = [];
            if (p4 && p4.note && p4.state !== "waiting") k4.appendChild(el("p", "hint", p4.note));
            if (p4 && p4.state === "proposed") {
              if (!hs.length && !sr.length) k4.appendChild(el("p", "hint", "No new place had enough on-topic conversations to propose."));
              hs.forEach(function (h) { var w = el("div", "scheck splace"), cb = document.createElement("input"), l = el("label", null, ""); cb.type = "checkbox"; cb.checked = true; cb.disabled = !may; cb.id = "pl" + hb.length; l.htmlFor = cb.id; l.appendChild(el("b", null, h.host)); l.appendChild(el("span", "hint", " " + h.on_topic + " on-topic of " + h.found + " found")); w.appendChild(cb); w.appendChild(l);
                (h.examples || []).forEach(function (x) { var a = el("a", "hlink", x.title); a.href = x.url; a.target = "_blank"; a.rel = "noopener noreferrer"; var sp = el("span", "hthread"); sp.appendChild(a); w.appendChild(sp); }); k4.appendChild(w); hb.push([cb, h]); });
              if (sr.length) k4.appendChild(el("p", "hint", "Subreddits"));
              sr.forEach(function (x) { var w = el("label", "scheck"), cb = document.createElement("input"); cb.type = "checkbox"; cb.checked = true; cb.disabled = !may; w.appendChild(cb); w.appendChild(el("b", null, "r/" + x.name)); w.appendChild(el("span", "hint", " " + x.on_topic + " on-topic conversations")); k4.appendChild(w); sb.push([cb, x]); }); }
            var a4 = el("div", "docacts"); k4.appendChild(a4);
            if (p4 && p4.state === "proposed" && (hs.length || sr.length)) btn(a4, "Follow the ticked ones", function (b) { if (needWord()) return; go("accept_setup", { p_tenant: c.id, p_step: "places", p_proposal: { hosts: hb.filter(function (x) { return x[0].checked; }).map(function (x) { return { host: x[1].host, name: x[1].host, found: x[1].on_topic }; }), subreddits: sb.filter(function (x) { return x[0].checked; }).map(function (x) { return x[1].name; }) }, p_on_word_of: word() }, b); });
            btn(a4, (p4 && p4.state !== "waiting" ? "Search again" : "Find the places") + " (about $" + Math.max(est, 0.01).toFixed(2) + ")", function (b) { go("start_setup", { p_tenant: c.id, p_step: "places" }, b); }, p4 && p4.state === "proposed" ? "btn small ghost" : "btn small");
            k4.appendChild(el("p", "hint", "This is the only step that runs paid searches, so it only starts when you press the button.")); }
          if (d.working) timer = setTimeout(function () { if (box.isConnected) load(); }, 10000);
        });
      }
      load();
    }
    function trackerStory() {
      pane.appendChild(el("p", "lead", "Your forum list is the end of a chain. This page shows each link: what we know about your company, where we look, what we find, and what is filtered out at each step, so that every conversation on the list has a reason to be there."));
      var box = el("div"); pane.appendChild(box); box.appendChild(el("p", "empty", "Loading\u2026"));
      Promise.all([authed(function (tk) { return call("/rest/v1/tenant?select=settings&id=eq." + c.id, null, tk); }),
                   authed(function (tk) { return call("/rest/v1/pain_point?select=id,slug,name&" + T + "&merged_into=is.null&limit=200", null, tk); }),
                   authed(function (tk) { return call("/rest/v1/entity_pain_point?select=pain_point_id&" + T + "&limit=5000", null, tk); })]).then(function (r) {
        if (!box.isConnected) return; box.textContent = ""; var k = r[0].ok && r[0].data && r[0].data[0] && r[0].data[0].settings ? r[0].data[0].settings.tracker : null;
        if (!k) { box.appendChild(el("p", "empty", "Forum tracking is not set up for this company yet.")); return; }
        var f = k.funnel, se = k.search, n = 0, num = function (x) { return Number(x || 0).toLocaleString("en-GB"); }, themes = Array.isArray(r[1].data) ? r[1].data : [], linked = {};
        (Array.isArray(r[2].data) ? r[2].data : []).forEach(function (x) { linked[x.pain_point_id] = (linked[x.pain_point_id] || 0) + 1; });
        var bar = el("div", "runbar ok"), open = el("a", "btn", "Open the forum list"); bar.appendChild(el("span", "dot")); bar.appendChild(el("div", "runtext", num(f.shown) + " conversations on the list, " + num(f.open) + " of them still open. Last scan " + new Date(k.last_scan).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) + "."));
        open.href = "#/forum-list"; bar.appendChild(open); box.appendChild(bar);
        function step(title, lines, total) { n++; var s2 = el("div", "tstep"), h = el("div", "thead2"); h.appendChild(el("span", "tnum", String(n))); h.appendChild(el("h3", null, title)); if (total !== undefined) h.appendChild(el("span", "tcount", total)); s2.appendChild(h); lines.forEach(function (l) { if (l) s2.appendChild(typeof l === "string" ? el("p", null, l) : l); }); box.appendChild(s2); return s2; }
        function chips(arr) { var w = el("div", "chips"); arr.forEach(function (a) { w.appendChild(el("span", "chip", a)); }); return w; }
        function rows(pairs) { var t = el("div", "trows"); pairs.forEach(function (p2) { if (!p2[1] && p2[1] !== 0) return; var r2 = el("div", "trow"); r2.appendChild(el("span", null, p2[0])); r2.appendChild(el("b", null, typeof p2[1] === "number" ? num(p2[1]) : p2[1])); t.appendChild(r2); }); return t; }
        function fold(label, node) { var d = el("details"); d.appendChild(el("summary", null, label)); d.appendChild(node); return d; }
        step("Who you are", ["Everything starts from one description of the company. The reader is told this each time it judges a conversation.", el("p", "tquote", c.name + " is " + k.describes + ". Customers are in " + k.region + ".")]);
        var own = k.names.filter(function (e) { return e.kind.indexOf("own") === 0; }), other = k.names.filter(function (e) { return e.kind.indexOf("own") !== 0; });
        step("The names we listen for", ["Your brands and products, with the other ways people write them, and the other makers people mention beside you.", chips(own.map(function (e) { return e.name; })), fold("Show the " + other.length + " other names", chips(other.map(function (e) { return e.name; })))], k.names.length + " names");
        var pl = el("div", "trows"); themes.sort(function (a, b) { return (k.by_theme[b.slug] || 0) - (k.by_theme[a.slug] || 0); }).forEach(function (t) { var r2 = el("div", "trow"); r2.appendChild(el("span", null, t.name)); r2.appendChild(el("b", null, (k.by_theme[t.slug] || 0) + " on the list \u00b7 " + (linked[t.id] || 0) + " products")); pl.appendChild(r2); });
        var go = el("a", "linkish", "See the pain points matched to products"); go.href = "#/pain-points-and-benefits/by-pain-point";
        step("The pain points", ["The problems your customers have. Each conversation we find is sorted into one of these, and each of your products is matched to the ones it addresses.", el("p", "hint", k.themes_note), fold("Show all " + themes.length, pl), go], themes.length + " pain points");
        step("Where we look", [rows([["Google searches written from your pain points and the problems matched to your products", se.pain_queries || 0], ["Google searches from question lists written by hand", se.questions], ["Topic searches inside named forums (" + se.sites_searched.length + " forums \u00d7 " + se.site_topics.length + " topics, plus your brand names)", se.site_searches], ["Reddit communities read each day", se.subreddits.length], ["Reddit searches each day", se.reddit_queries.length], ["Forum feeds read each day", se.feeds.length]]),
          se.pain_examples && se.pain_examples.length ? fold("Show examples of the pain point searches", chips(se.pain_examples)) : null, fold("Show examples of the hand-written questions", chips(se.examples)), fold("Show the forum topics and Reddit searches", chips(se.site_topics.concat(se.reddit_queries))), fold("Show the Reddit communities", chips(se.subreddits.map(function (x) { return "r/" + x; }))),
          el("p", "hint", "Google searches were last run on " + new Date(se.last_search).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) + ". " + Object.keys(se.feeds_refused).length + " forums do not let us read their feed, so they are covered by search only.")]);
        step("What we found", [rows([["From Reddit", f.from_reddit], ["From Google search", f.from_search], ["From forum feeds", f.from_feeds]])], num(f.found) + " conversations");
        step("Places we may not post", ["Conversations on a forum whose rules exclude companies, or whose rules nobody has read yet, go no further.", rows([["Set aside", f.place_excluded]])], num(f.found - f.place_excluded) + " left");
        step("Read and sorted", ["Each remaining conversation is read once. The reader says what is being asked, the difficulty behind it, which pain point it belongs to and which names appear.", rows([["Not about this kind of equipment", f.off_topic], ["A complaint, injury or clinical matter for a person, not a reply", f.for_a_person], ["Asks about a product type you sell", f.product_question], ["Describes a need your equipment addresses", f.problem_question], ["Names you or one of your ranges", f.brand_mention]])], num(f.on_topic) + " left");
        step("Outside your region", ["Dropped only when the text shows the person is elsewhere, for example a price in dollars.", rows([["Dropped", f.outside_region]])], num(f.candidates) + " left");
        step("Could someone here add something useful?", ["A second reading asks one question: could a person at " + c.name + " add something useful from knowledge of this equipment?", rows(Object.keys(f.screened_out).sort(function (a, b) { return f.screened_out[b] - f.screened_out[a]; }).map(function (a) { return [a, f.screened_out[a]]; })), el("p", "hint", "Dropped conversations stay visible at the bottom of the list with the reason, so a wrong call can be seen and corrected.")], num(f.shown) + " left");
        step("The list", [rows([["Shown", f.shown], ["Still open for replies (last post within " + k.open_months + " months)", f.open], ["Name a product or brand", f.names_a_product], ["Fit none of the pain points and suggest a new one", k.by_theme["new"] || 0]])], num(f.shown) + " conversations");
        step("What it learns from you", ["When someone marks a conversation as commented or not relevant, the reason is kept. Repeated reasons become a proposed rule, which is used only once a person accepts it.", rows([["Marks made so far", String(k.learned.marks)], ["Rules accepted", String(k.learned.rules)]])]);
        var gap = el("div", "notice"); gap.appendChild(el("b", null, "How the chain joins up. ")); gap.appendChild(document.createTextNode("Your documents give the facts. The facts give each product its benefits and the customer problems it addresses. Those problems, grouped under the pain points in step 3, are what the searches in step 4 are written from. When you confirm, reword or reject a problem, the searches follow at the next rebuild.")); box.appendChild(gap);
      });
    }

    // ---- Help: one page of instructions for each page or tab. `video` takes a Loom address when one is recorded.
    var HELP = [
     {
      "slug": "free-check",
      "group": "Start here",
      "title": "The free check, and what changes when you subscribe",
      "go": "home",
      "goLabel": "Open Home",
      "intro": "A free check reads a company's public website once and shows a sample of what it found. This page explains what it does, what it leaves out, and what happens to it when the company subscribes.",
      "steps": [
       "Sign up with your name, company, website and a work email at the website's own domain. We send a sign-in link. There is no password.",
       "Press the button. A first look starts at once: up to three things your website states, each with the page it came from, and the first place two of your pages disagree, if there is one.",
       "Sign in from the link. The full check starts then, and the page lists each stage as waiting, working or done, with the first look above them.",
       "Come back later. We email when the first results are ready and again when everything is done.",
       "Read the results. Each kind shows its true count and the best three in full. The rest are hidden.",
       "Subscribe to see everything. The free check becomes your account."
      ],
      "notes": [
       "It reads your public website only, up to a fixed number of pages. It reads no uploads, no video and no connected storage.",
       "The first look reads the home page and the few pages it links to most plainly. It is not your results: the full results replace it. If it finds no contradiction it says so. It never suggests one.",
       "If a stage takes longer than usual the page says so. If a stage stops, we try it once more. If it stops again that part is marked as missing, the other stages still run, and we are told. What was found before is always shown.",
       "If your results will be late or a part is missing, we email you once to say so, and once when they are ready.",
       "It does not run AI answer tracking and it writes no content.",
       "It searches for forum conversations once and does not repeat the search each week.",
       "A fact marked 'checked against its source' was read a second time against the passage it came from. It has not been confirmed by a person at your company. Nothing in a free check has.",
       "The profile, the pain points and the searches are used as we proposed them, reviewed by nobody. After you subscribe they are offered to you for review on Set-up.",
       "There is one free check for each website. It runs once and is not refreshed.",
       "If you do not subscribe, the results are kept for a fixed number of days and then deleted."
      ],
      "why": [
       "See what your own website states before you pay for anything.",
       "When you subscribe nothing is read twice: the check becomes the account, the hidden results appear and the rest of your website is read.",
       "You review what we proposed before it is treated as yours."
      ]
     },
     {
      "slug": "finding-your-way",
      "group": "Start here",
      "title": "Finding your way around",
      "go": "sources",
      "goLabel": "Open Sources",
      "intro": "VeroContext gathers what your company says about its products, checks that it agrees with itself and with other websites, and keeps a list of facts you can stand behind.",
      "steps": [
       "Use the dark panel on the left to move between the main areas. Select a heading such as Sources or Fact checks to fold its pages away, and again to bring them back. The panel scrolls when it is longer than your screen.",
       "Home is the first page you see. It lists what is waiting for a person, then shows where things stand.",
       "A number beside an item means something there is waiting for you.",
       "Your name, top right, opens People, Verification settings and Sign out. People and Verification settings are shown to admins and to your agency.",
       "Each page has its own address, so you can refresh the browser, use Back, or bookmark a page.",
       "A sensible first visit: check Sources, then work through Contradictions, then look at Unverified facts."
      ],
      "notes": [
       "You sign in with a link sent to your email. There is no password.",
       "If you are signed in for an agency, you will be asked on whose word at the company you are recording a decision."
      ],
      "why": [
       "One place holds what your company says about its products, so your team, your website and AI assistants all work from the same facts.",
       "You see what needs your attention as a short list with numbers, not a pile of documents.",
       "Most facts are settled for you from your own documents. You are asked only where a person is needed."
      ]
     },
     {
      "slug": "home",
      "group": "Start here",
      "title": "Home",
      "go": "home",
      "goLabel": "Open Home",
      "why": [
       "You see in one place what is waiting for a person at your company.",
       "You can tell at a glance how far along your documents, facts, pages and AI answers are."
      ],
      "intro": "What needs doing, then where things stand.",
      "steps": [
       "Read Things to do first. Each line says what is waiting and why it matters.",
       "Select the button on a line to go to the page where you deal with it.",
       "Under Where things stand, each box is a count. Select a box to open the page behind it.",
       "When nothing is waiting, the list says so."
      ],
      "notes": [
       "The counts are for your whole company, not only for you. Someone else may clear an item before you do.",
       "The AI answers box shows wrong answers first. Until five days of answers are in, it says so."
      ]
     },
     {
      "slug": "set-up",
      "group": "Start here",
      "title": "Set-up",
      "go": "set-up",
      "goLabel": "Open Set-up",
      "why": [
       "The forum list finds your customers' conversations because it knows what you sell and how your customers talk. This is where that is decided, in plain lists you can read and change.",
       "You are ready in an afternoon. We write every list from your own documents; you correct what we got wrong.",
       "It works in your country. Searches are run from there, and conversations from elsewhere can be set aside."
      ],
      "intro": "Four steps that tell the forum tracker what to listen for. Each is written for you from your documents, and nothing is used until you accept it.",
      "steps": [
       "Choose your country and save it.",
       "Step 1: press Write the profile. Read the one-line description, the product families, your brand names, the product names, the topics and the filter words. Change anything that is wrong, one item per line, then press Accept the profile.",
       "Step 2 is proposed as soon as you accept step 1. Untick any pain point that is not a problem your customers have, reword any that is nearly right, then press Accept the ticked ones.",
       "Step 3 writes itself: the searches, from the pain points you accepted. Read the sample.",
       "Step 4: press Find the places. It shows what the searches will cost before you press. Come back in half an hour, untick any place you do not want, and press Follow the ticked ones."
      ],
      "notes": [
       "The filter words matter most. A conversation containing none of them is left out before anything reads it, so a missing everyday word (what your customers call the thing, not what your catalogue calls it) loses conversations silently. If in doubt, add the word.",
       "Brand names are searched inside every place you follow, and that kind of search costs about three times a plain one. Keep the list to names people really use.",
       "Step 4 is the only step that spends on searches, and it never starts by itself.",
       "A place is proposed only where two or more on-topic conversations were actually found (three for a subreddit). Following a place does not mean posting is allowed there: its rules are read next, and shown beside each conversation.",
       "You can come back and change any list later. Save changes on step 1 takes effect at the next daily run.",
       "Only an admin can change set-up. Your agency can do it for you if you have allowed that, and must record whose word it acted on.",
       "English only for now, in six countries: the United Kingdom, Ireland, the United States, Canada, Australia and New Zealand."
      ]
     },
     {
      "slug": "sources-overview",
      "group": "Sources",
      "title": "Sources: Overview",
      "go": "sources",
      "goLabel": "Open Overview",
      "intro": "This is where you tell us where your company's information lives, and where you see how much of it has been read and analysed.",
      "steps": [
       "Read the status cards at the top. Each kind of source shows how many items we hold, how many have been read, and how many have been analysed for facts.",
       "Under Website, enter your domain. Choose whether we respect robots.txt, whether to include subdomains, and add any second domains you own.",
       "Under Uploads, drop in PDF, Word or text files, up to 40 MB each. Each file shows its progress: waiting, read, then analysed.",
       "Under YouTube, save your channel's address, then press Connect with Google. Sign in with the Google account that owns the channel and grant access. You come back to this page and reading starts.",
       "Google Drive, OneDrive and Dropbox are listed but cannot be connected yet."
      ],
      "notes": [
       "A file that looks private, for example accounts, customer lists or staff records, is held and not read. Only an admin at your company can release or remove it.",
       "A file we already hold is not read twice.",
       "Facts drawn only from an uploaded document are marked Internal.",
       "YouTube: we read the captions of your public videos, through Google, with the owner's permission. Private and unlisted videos are never read. A video with no captions cannot be read.",
       "Google's page says we can see, edit and delete your videos and captions. That is the only permission Google offers for reading captions. We only read. Disconnect at any time and the permission is given back.",
       "Captions written by a person are used when a video has them. Otherwise we use the ones YouTube made from the sound, which can mishear names and figures. The screen says how many are of that kind.",
       "Google limits how many transcripts can be read in a day, so a large channel is read over several days, newest first. Each transcript is screened like an uploaded file before it is kept.",
       "If you sign in as a different channel from the one saved, nothing is connected."
      ],
      "why": [
       "Set up once, and your website, brochures and manuals are read for you. Nobody has to retype a specification.",
       "You can see how complete your knowledge base is at a glance, by kind of source.",
       "Private files are held back until an admin decides, so adding documents is safe."
      ]
     },
     {
      "slug": "documents",
      "group": "Sources",
      "title": "Documents: All documents",
      "go": "documents",
      "goLabel": "Open Documents",
      "intro": "Every document in your knowledge base in one list: web pages, PDFs, Word files, text files and notes.",
      "steps": [
       "Use the type menu to show one kind of document, or type part of a name or address in the search box.",
       "Read across a row: type, where it came from, the document's own date, the date we read it, how many facts came from it, and the products it is mostly about.",
       "Choose Open the original to see the page or file on your website.",
       "Choose View the text we hold to see exactly what we read. Facts are drawn from this text.",
       "Tick Show retired to see documents taken out of the knowledge base. A reviewer can choose Bring back."
      ],
      "notes": [
       "The document date is what the document says about itself: the website's last-modified date for a page, or the date stored inside a file. We do not check it.",
       "Documents you supplied directly have no web address, so only the text view is available for them."
      ],
      "why": [
       "You always know what your knowledge base rests on: every document, its date and what came from it.",
       "You can show a colleague or a customer exactly where a figure came from in seconds.",
       "Out-of-date documents are easy to spot and take out before they mislead anyone."
      ]
     },
     {
      "slug": "new-versions",
      "group": "Sources",
      "title": "Documents: Possible new versions",
      "go": "documents/versions",
      "goLabel": "Open Possible new versions",
      "intro": "When we hold two documents that look like an older and a newer edition of the same thing, they are paired here so the old one can be retired.",
      "steps": [
       "Compare the two sides. Each shows the name, type, date and how many facts came from it.",
       "Open both if you are unsure, using the links under each name.",
       "Choose Retire the older one if the newer replaces it.",
       "Choose They are different documents if both should stay, for example two products with similar names."
      ],
      "notes": [
       "Retiring removes the old document from the knowledge base, along with any unconfirmed fact that rested only on it. The text is kept, and it can be brought back from the All documents tab.",
       "Pairs are suggested by name and shared text. Products named by a number, such as a 6 and an 8 model, are sometimes paired wrongly. Dismiss those.",
       "A new edition that was also renamed will not be spotted."
      ],
      "why": [
       "Old editions stop feeding out-of-date figures into your answers the moment you retire them.",
       "You decide in one click, with both documents side by side, without hunting through folders.",
       "Nothing is lost: a retired document can be brought back."
      ]
     },
     {
      "slug": "external-sources",
      "group": "Sources",
      "title": "External sources",
      "go": "external-sources",
      "goLabel": "Open External sources",
      "intro": "Other websites that describe your products: directories, retailers, reviewers, manufacturers and public bodies. You choose which ones we follow.",
      "steps": [
       "Read the status bar. It shows whether a search is running, when the last one finished and what it found.",
       "Work through To review. Each site shows how it was found: cited in AI answers, ranking for a product name, or linking to your product pages.",
       "Open Pages we found to see the actual pages before deciding.",
       "Choose Follow for a site worth checking against your documents, or Ignore for one that is not relevant.",
       "To add a site we did not find, type its address under Add a site yourself.",
       "Choose Refresh to search again. The number beside it is how many refreshes your plan has left this month."
      ],
      "notes": [
       "A search takes about twenty minutes. You can leave the page.",
       "Pages of a site you follow are read within a few minutes, and any differences appear under Fact checks, External contradictions.",
       "We read politely: we say who we are, obey each site's robots.txt and read slowly. Some sites refuse, and PDFs on other sites are not read.",
       "Sites that appear because a product shares its name with something else are expected. Ignore them."
      ],
      "why": [
       "You find out which other websites describe your products, including the ones AI assistants quote when buyers ask about you.",
       "You choose which sites matter, so your time goes on the sources that shape what buyers are told.",
       "It runs for you. A fresh search is one button."
      ]
     },
     {
      "slug": "contradictions",
      "group": "Fact checks",
      "title": "Contradictions",
      "go": "contradictions",
      "goLabel": "Open Contradictions",
      "intro": "Places where two of your own documents say different things about the same product. Each one needs a person to settle it.",
      "steps": [
       "Read the two statements and the document each came from.",
       "Choose the statement that is right. The other is retired.",
       "Choose Both are right if they do not really conflict, for example different sizes or versions. You can add a short reason.",
       "Choose Neither is right and type the correct answer. It replaces both."
      ],
      "notes": [
       "A contradiction is never settled automatically, whatever your verification settings.",
       "Your choice is recorded with your name. Agency staff must name the person at the company whose word they are acting on."
      ],
      "why": [
       "You catch two of your own documents disagreeing before a customer or an AI assistant does.",
       "Each one is settled once, by a named person, and the answer is kept.",
       "Your team stops giving different answers to the same question."
      ]
     },
     {
      "slug": "unverified-facts",
      "group": "Fact checks",
      "title": "Unverified facts",
      "go": "unverified-facts",
      "goLabel": "Open Unverified facts",
      "intro": "Facts we have drawn from your documents that your verification settings do not accept as stated. They wait here for a person to confirm.",
      "steps": [
       "Use the filter to show one kind of fact at a time.",
       "Read the fact and the source beneath it. The quoted words are taken from the document.",
       "Confirm a fact you know to be right.",
       "To confirm a whole document: open \"Confirm a whole document at once\" at the top, find the document, press Confirm all, then press again to say yes."
      ],
      "notes": [
       "Which facts land here depends on Verification settings. On Standard, website statements and manufacturer specifications are accepted as stated, and advice and policy need one person.",
       "If you can read this page but not confirm, ask your admin for permission.",
       "Every fact is checked twice by us against the passage it came from. One that fails is sent here with the reason, for example a figure that does not match the document. Pick Our check found a problem in the filter to see these first, then correct the fact or retire it.",
       "Confirming a whole document is for a document you know is right, such as your own current brochure. It confirms every waiting fact we took from it on your word. Facts in a contradiction and facts our own check found a problem with are never included.",
       "Facts about your company itself (where you are, who you serve, your services, delivery, accreditations) are read from your About, Contact and service pages by a separate reader, and appear under your company's name."
      ],
      "why": [
       "Only the facts that need a human eye are put in front of you. Everything your settings accept is handled already.",
       "Each confirmation takes a click and is recorded with your name, so there is a clear trail.",
       "The more you confirm, the more your team and your published content can rely on.",
       "Mistakes made by our own reading are caught before they reach a product page, and shown to you with the reason."
      ]
     },
     {
      "slug": "external-contradictions",
      "group": "Fact checks",
      "title": "External contradictions",
      "go": "external-contradictions",
      "goLabel": "Open External contradictions",
      "intro": "Places where a website you follow says something about one of your products that your own documents do not. Either side may be the one that is out of date.",
      "steps": [
       "Read both sides. Yours shows the statement and the document it came from. Theirs shows the exact words from their page, with a link to open it.",
       "Choose Their site is wrong if your documents are right. The correction is added to the To raise with sites tab.",
       "Choose Ours is wrong if they are right. Type the statement as it should stand. Your old statement is retired and the new one takes its place.",
       "Choose Not a real difference if the two are not about the same thing.",
       "Open To raise with sites. For each site, choose Copy the note, send it to the site yourself, then choose Mark as raised.",
       "The Decided tab keeps the record. Decide again is offered except where your own fact was replaced."
      ],
      "notes": [
       "We never contact another website. Raising a correction is for you or your agency.",
       "Check the note before you send it. It is a plain starting point.",
       "Differences are found by software and some will be wrong, especially where a product comes in several sizes. Some real ones will be missed."
      ],
      "why": [
       "You see where another website gives buyers a different figure from yours, before it costs you a sale or a complaint.",
       "Sometimes the other site is right. That is a cheap way to find an error in your own documents.",
       "Correcting the record is made easy: a ready note for each site, and a list of what has been raised."
      ]
     },
     {
      "slug": "verified-facts",
      "group": "Fact checks",
      "title": "Verified facts",
      "go": "verified-facts",
      "goLabel": "Open Verified facts",
      "intro": "The facts that stand: confirmed by a person, or accepted from their source under your verification settings.",
      "steps": [
       "Use the filter to show one kind of fact.",
       "Read the label on each fact. It says whether it was accepted from a document, accepted from the website only, or confirmed by a person, and by whom.",
       "Check the source beneath the fact if you want to see where it came from."
      ],
      "notes": [
       "Accepted from the website only means we found the figure on your website but not in a manufacturer's document.",
       "A fact marked Internal came only from a document you uploaded.",
       "A fact accepted from a document has passed our second check against the passage it came from. It has still not been confirmed by a person."
      ],
      "why": [
       "This is the list you can stand behind: every fact with its source and who confirmed it.",
       "It is what your answers, your content and your context layer are built from, so they stay consistent.",
       "When someone asks where a figure came from, the answer is one click away."
      ]
     },
     {
      "slug": "llms-txt",
      "group": "Context Layer",
      "title": "llms.txt",
      "go": "llms-txt",
      "goLabel": "Open llms.txt",
      "why": [
       "AI assistants that visit your site get a short, accurate map of who you are and where your product facts are, written by you and not guessed.",
       "It is built for you from facts you have already settled, so it takes no writing.",
       "It stays honest: it lists only products that have a fact page behind them."
      ],
      "intro": "llms.txt is a short index file that sits at the top level of a website for AI assistants to read, in the same way robots.txt sits there for search engines.",
      "steps": [
       "Read the page as it will appear. It has a one-line summary of your company, a link to your llm-info page, and a line for each product.",
       "Choose a download: Plain text or Markdown for the file itself, Word or HTML if you want to pass it round for review.",
       "Give the file to whoever looks after your website and ask them to save it as llms.txt at the top level, so it opens at yoursite.com/llms.txt."
      ],
      "notes": [
       "We do not publish anything to your website. You place the file.",
       "No search engine or AI company has said this file improves how you are ranked or cited. It is a cheap, sensible addition, not a promise.",
       "It is rebuilt when your facts change. Approve it before you use it: the downloads then give the approved copy, and the page tells you when a newer version is waiting."
      ]
     },
     {
      "slug": "llm-info",
      "group": "Context Layer",
      "title": "llm-info",
      "go": "llm-info",
      "goLabel": "Open llm-info",
      "why": [
       "One page gives AI assistants, journalists and new staff the same accurate account of your company.",
       "Each line is drawn from your own documents, so you are not relying on what other websites say about you.",
       "It links every product to its fact page, which makes your whole range easy to find and quote."
      ],
      "intro": "llm-info is a single page about your company: what you do, who you serve, key facts, and your products with a line on each.",
      "steps": [
       "Read it through as a customer would. Check the summary at the top and the key facts.",
       "If a line is wrong or out of date, correct the fact under Fact checks. The page is built from those facts.",
       "Download it as HTML or Word for your web team, or Markdown if your site uses it.",
       "Publish it as a page on your site. /llm-info/ is the usual address."
      ],
      "notes": [
       "The sentences are written by software from your facts, and each is kept only if it rests on a fact and every figure in it appears in that fact. Read it before you publish it all the same.",
       "A fact that is accepted from an old document will appear here until someone corrects or retires it.",
       "Approve the page before you use it. When a fact changes it is rewritten, your approved copy stays as it was, and What changed shows the difference."
      ]
     },
     {
      "slug": "pain-points-and-benefits",
      "group": "Context Layer",
      "title": "Pain points and benefits",
      "go": "pain-points-and-benefits",
      "goLabel": "Open Pain points and benefits",
      "why": [
       "You see, product by product, which customer problems you can honestly speak to, with the fact that backs each one.",
       "You stay in charge of how your customers are described: confirm a problem, put it in your own words, or throw it out.",
       "You see what people are really asking in public, grouped into problems and counted, beside what your documents say you solve.",
       "The gaps show themselves: a problem people keep raising that no product page answers.",
       "The forum searches are written from this list, so correcting it here sharpens what the forum list finds."
      ],
      "intro": "The problems your customers describe, from two places: your own documents, and the conversations on your forum list.",
      "steps": [
       "Start on By product. Find a product and read its rows: the problem on the left in the customer's words, what the product does about it on the right.",
       "For each problem choose one: That is right, Reword it, or Not a problem our customers have. Undo puts it back as we wrote it.",
       "Where a row carries a Forum theme label, that problem belongs to one of the pain points the forum tracker follows.",
       "Switch to By pain point to turn it round: each pain point, how many conversations on your forum list carry it, and which products address it.",
       "Look for pain points with conversations and no product. That is content or product information you are missing.",
       "Open Heard in conversations. Each row is one problem people are seen asking, with how many conversations it came from and up to three of them to open.",
       "Read the right-hand side of each row: the products whose pages answer it, or No product page answers this yet.",
       "Under none of your pain points lists problems that fit nowhere. Where one keeps coming up, choose Make this a pain point and name it.",
       "If a heard problem is not one your customers have, choose Not a problem our customers have. It leaves the list and the searches."
      ],
      "notes": [
       "The benefit on each row is taken from a fact in your documents and checked against it twice. The problem beside it is our reading of what that fact solves, which is why it is yours to challenge.",
       "A problem you reject is never written again for that product. One you confirm or reword is kept as it is.",
       "Your change reaches the product page and the forum searches at the next rebuild, not at once.",
       "If a benefit is wrong, correct the fact under Fact checks.",
       "A row marked Heard in conversations is a problem on a product page that people are also seen asking about. From your documents only means we have not seen anyone ask it yet. That is not proof nobody does: the forum list covers the places we search.",
       "A heard problem is our wording of what several people asked, never a quotation. Most are heard once or twice, so read the count before giving one weight.",
       "New conversations are sorted into problems once a day. A conversation the screen filtered out is not counted."
      ]
     },
     {
      "slug": "product-pages",
      "group": "Context Layer",
      "title": "Product pages",
      "go": "product-pages",
      "goLabel": "Open Product pages",
      "why": [
       "Every product gets a clear, consistent page that answers what buyers ask: what it helps with, who it is for, the specification and common questions.",
       "Your team, your website and AI assistants all give the same answer, because they read the same page.",
       "Nothing is invented. Each sentence traces back to your own brochures, manuals and website.",
       "A page keeps up by itself. When a fact is corrected or added, the page is rewritten, and the copy you approved stays as it was until you approve the new one."
      ],
      "intro": "A page of facts for each product that has enough settled facts, laid out the same way every time.",
      "steps": [
       "Pick a product from the list, or type part of its name in the search box.",
       "Read the page: a one-line summary, what it helps with, who it is for, what it is not suitable for, the specification, questions and answers, and where the facts come from.",
       "When it reads right, choose Approve this page. The approved copy is then what the downloads give.",
       "Download it as Markdown, Word or HTML.",
       "Use it as the product information on your website, as a handout, or as your team's answer sheet. When it is on your website, choose We have put this on our website, so we can tell you when that copy falls behind.",
       "When a page says a newer version is waiting, open What changed. It lists the lines that went and the lines that are new. Then choose Approve the newer version, and update your website."
      ],
      "notes": [
       "A product needs ten or more facts that stand before a page is written for it.",
       "Every sentence is read by two AI models that did not write it, from two different makers. A sentence stays only if both agree your facts state it. One that is refused goes back to be rewritten once, and is read again; if it still fails it is left out.",
       "The specification lists what your documents state. The product as supplied comes first, then a table for each named version, then parts and accessories, so one version's figure is not read as another's.",
       "If something on a page is wrong, correct the fact under Fact checks. Do not edit the download and leave the fact as it is, or the next build will bring the error back.",
       "The dot beside each product: green is approved and up to date, amber is approved with a newer version waiting, grey is not yet approved, red is waiting to be rebuilt.",
       "A page is marked as waiting when a fact about its product is added, corrected or withdrawn, or when you rule on one of its customer problems. Waiting pages are rebuilt once a day; Rebuild now asks for it sooner.",
       "A page cannot be approved while it is waiting to be rebuilt.",
       "If a fact behind your approved copy is later withdrawn, the page says so in red. The approved copy is not changed for you: approve the newer version.",
       "We never put a page on your website or anywhere public. Every approval is kept, with who approved it and when."
      ]
     },
     {
      "slug": "content-planner",
      "group": "Context Layer",
      "title": "Content Planner",
      "go": "content-planner",
      "goLabel": "Open Content Planner",
      "why": [
       "You get a plan of the guidance pages your website could have, with the reason for each one.",
       "You can see which pages you already have, so nothing is planned twice.",
       "A page you accept is written from your own facts and waits for your approval.",
       "You learn which questions people ask that your documents cannot yet answer."
      ],
      "intro": "The guidance pages your website could have, by category, with what you already have, what is proposed, and a draft of each page you accept.",
      "steps": [
       "Read Where the plan stands. Each row is a category of what you sell. The last column shows how often AI assistants name you on that subject today.",
       "Open a category. Proposed pages are grouped by kind. Select a kind to open it. The highest priority is first.",
       "Each proposed page shows the search it answers, how often that search is made, and how often the subject comes up in public conversations.",
       "Open What people are heard asking to see the questions the page must answer.",
       "Open What goes on a page of this kind to see what the page will contain.",
       "Select Accept and write this page if you want it. If you do not, write the reason and select Not wanted. Not wanted can be undone.",
       "An accepted page is written in a few minutes. Select Read the draft in Guidance pages and approve it.",
       "Read Questions your documents could not answer. Add a document that answers them, then select Write it again from the facts as they stand."
      ],
      "notes": [
       "More pages are offered than you will want. Choose the ones that fit your business. Declining a page costs nothing.",
       "How pages are chosen. What you sell is grouped into categories people search for, and into types by who each thing is for. Each page answers one search and no other page competes with it.",
       "The pages already on your website are read first, and are part of the plan.",
       "A type page is proposed only where two or more of the things you sell share the type.",
       "A search that is far bigger than the others around it is checked against the live results. If people searching it want something else, the page is set aside and the reason is shown.",
       "The phrase for each category is chosen from several that were tested. The tested phrases and their monthly searches are shown under the category name.",
       "Priority is High, Medium or Low. It is a judgement from the signals shown, not a forecast of visits.",
       "A page is written only from facts in use. Every sentence is checked against the facts by two separate readers, and a sentence that fails is left out. A page needs at least 10 facts.",
       "Nothing is put on your website from here. A draft waits in Guidance pages for your approval.",
       "The plan grows over time and a decision you have made is never changed by a rebuild.",
       "We cannot promise that a page will be cited by an AI assistant. Prompt tracking shows whether the answers change."
      ]
     },
     {
      "slug": "guidance-pages",
      "group": "Context Layer",
      "title": "Guidance pages",
      "go": "guidance-pages",
      "goLabel": "Open Guidance pages",
      "why": [
       "You get the pages that help a buyer choose, compare or understand, written from your own facts.",
       "Each one is ready to read, approve and put on your website.",
       "Nothing is invented. Each sentence traces back to your own documents."
      ],
      "intro": "The pages you accepted in Content Planner, written and waiting for your approval.",
      "steps": [
       "Pick a page from the list, or type part of its title in the search box.",
       "Read it: an opening answer, a table of figures where your documents give them, sections, questions and answers, and where the facts come from.",
       "When it reads right, choose Approve this page.",
       "Download it as Markdown, Word or HTML and put it on your website. Then choose We have put this on our website.",
       "To add what is missing, go back to Content Planner, read the questions your documents could not answer, add a document that answers them, and write the page again."
      ],
      "notes": [
       "A page appears here a few minutes after you accept it in Content Planner.",
       "A page can be short. Only what your facts state is written, and a sentence that two separate readers do not both accept is left out.",
       "The table is built by rule from the figures in your facts. Not stated means your documents give no figure.",
       "A guidance page states what your documents say. It does not decide any one person's own case.",
       "If something is wrong, correct the fact under Fact checks, then write the page again from Content Planner.",
       "A guidance page is not rewritten automatically when a fact changes. Write it again from Content Planner.",
       "We never put a page on your website or anywhere public."
      ]
     },
     {
      "slug": "prompt-tracking",
      "group": "Prompt tracking",
      "title": "Prompt tracking",
      "go": "prompt-tracking",
      "goLabel": "Open Prompt tracking",
      "why": [
       "You can see what ChatGPT, Gemini, Perplexity and Google's AI Mode tell people about your products, and where they get it wrong.",
       "The same questions are asked again over time, so you can see whether the answers change after your pages go on your website."
      ],
      "intro": "A fixed set of questions put to AI assistants, day by day, with each answer scored against your facts.",
      "steps": [
       "Read the note at the top. Until five days are in, the figures are a first look.",
       "In The reading so far, each assistant has its own row. Wrong comes before right.",
       "The row Claude, search off is different from the others. It answers from what the model already holds, with no web search. It shows what is known about you before anyone looks you up.",
       "Under Day by day, choose what to follow: wrong answers, right answers, being named, or your website being a source.",
       "Before and after your pages compares answers from before a product's page went on your website with answers since.",
       "What was asked, and how shows which model answered. If a provider changes its model, it is marked.",
       "At the foot of the page, Product lines followed in depth lists every product line. Tick the ones to follow in depth, up to the number your plan holds. Ticking never buys anything."
      ],
      "notes": [
       "How questions are chosen: for each product we pick the facts where a wrong answer could cause harm or a wrong purchase, such as a weight limit. Each gets an importance from 1 to 5, weighed by how often people search for that kind of question and how often the problem comes up in public conversations.",
       "Rows are never added together. Each assistant finds its answers a different way.",
       "An assistant gives a different answer each time. A small move between two days is not a change.",
       "We cannot promise that an assistant's answers will change. This page is how you find out whether they did.",
       "To follow more than your plan holds, press Add product lines to your subscription. Say how many. You see the monthly price and what is charged today, as Stripe works them out, and you tick a box to agree before anything is charged. Then you choose which.",
       "Unticking a product line stops it and keeps what was gathered. A product line ticked in its place starts at the next monthly run."
      ]
     },
     {
      "slug": "prompt-coverage",
      "group": "Prompt tracking",
      "title": "Prompt coverage",
      "go": "prompt-coverage",
      "goLabel": "Open Prompt coverage",
      "why": [
       "You can see, question by question, which assistants get your facts wrong.",
       "You can read exactly what was said."
      ],
      "intro": "Every question, and how each assistant answered it each day.",
      "steps": [
       "Choose About your facts or No brand in the question.",
       "Each mark is one day's answer, oldest first. A filled circle is right, a square is wrong, an empty circle is no specific answer.",
       "Questions with the most gaps come first.",
       "Select a question to read the answers, the sources given, and why the question was chosen.",
       "If the assistant is wrong, put the product's page on your website and mark it under Product pages.",
       "If the assistant is right and our fact is wrong, correct the fact under Fact checks.",
       "Write a note on any question and select Save note. Use it to say what you want changed, or what you know that explains the answers.",
       "To drop a question, select Stop asking this question, give the reason, and confirm. It moves to Questions no longer asked with its reason, and can be brought back."
      ],
      "notes": [
       "Answers are scored by a model. A wrong score is worth checking by eye.",
       "Some product names are shared with other makers' products. An assistant may be answering about a different product.",
       "Gaps are counted over the assistants that search the web. The search-off model is shown beside them and not counted."
      ]
     },
     {
      "slug": "prompt-sources",
      "group": "Prompt tracking",
      "title": "Prompt sources",
      "go": "prompt-sources",
      "goLabel": "Open Prompt sources",
      "why": [
       "You can see which websites the assistants rely on when they answer questions about your products and your market.",
       "You can see whether your own website is one of them."
      ],
      "intro": "The websites assistants gave as sources, most used first.",
      "steps": [
       "Find your own website in the list. It is marked You.",
       "The first table groups the websites by kind: yours, other makers, shops and directories, official bodies, news, social.",
       "Look at who is above and around you. These are the pages an assistant reads before it answers.",
       "A website that is wrong about your products is worth following up under External contradictions."
      ],
      "notes": [
       "A website counts once for each answer it appears in.",
       "Being a source is not the same as being recommended.",
       "The kind of each website is judged by a model from its name and has not been checked by a person."
      ]
     },
     {
      "slug": "who-is-named",
      "group": "Prompt tracking",
      "title": "Who is named",
      "go": "who-is-named",
      "goLabel": "Open Who is named",
      "why": [
       "You can see who the assistants recommend when someone asks about a problem you solve without naming a brand.",
       "You can see whether you are named at all."
      ],
      "intro": "The names assistants recommend for questions with no brand in them.",
      "steps": [
       "Your company is the first row, whether or not you were named.",
       "The rows below are the names that were recommended, most often first.",
       "Named first counts the answers where that name came before any other.",
       "Who is named, by topic groups the questions by the kind of product that answers them. Read along a row to see who the assistants recommend for that topic, and whether you are among them.",
       "Choose By assistant to see the same counts for each assistant instead.",
       "Choose Makers and brands or Shops and suppliers to compare yourself with one kind of company at a time."
      ],
      "notes": [
       "Names are read from the answers by a model, as written. One company can appear under two spellings.",
       "With few questions, a single answer moves a row a long way."
      ]
     },
     {
      "slug": "what-is-said",
      "group": "Prompt tracking",
      "title": "What is said",
      "go": "what-is-said",
      "goLabel": "Open What is said",
      "why": [
       "You can see whether the assistants recommend you or only mention you.",
       "You can see what they claim about you, so a wrong claim can be corrected at its source.",
       "You can see the reservations they give, which are the points your own pages should answer."
      ],
      "intro": "How the assistants speak of you when they name you.",
      "steps": [
       "How you are recommended counts, for questions with no brand in them, how often you were named, recommended, and put first.",
       "Tone, when you are named counts positive, mixed or negative, and plain description.",
       "Read Reservations given first. Each is a reason an answer held back from recommending you.",
       "Under Claims to check, compare each claim with your facts. If it is wrong, find where it comes from under Prompt sources.",
       "Praised for shows what the answers give as reasons to choose you."
      ],
      "notes": [
       "All of this is read from the answers by a model, once for each answer. It has not been measured against a person's reading.",
       "Phrases are grouped by wording. One point made two ways can show as two rows."
      ]
     },
     {
      "slug": "people",
      "group": "Your account",
      "title": "People",
      "go": "people",
      "goLabel": "Open People",
      "intro": "Who at your company can sign in, and what each person can do. Shown to admins and to your agency.",
      "steps": [
       "Open your name, top right, and choose People.",
       "Under Invite someone, enter their email address and choose Admin or User.",
       "They receive an email with a link. There is no password to set.",
       "Change a person's level or remove them from the list at any time."
      ],
      "notes": [
       "An admin can do everything and manage this list.",
       "A user starts with a standard set of permissions, which an admin can change later."
      ],
      "why": [
       "Bring in the people who know the products, so questions go to the person with the answer.",
       "Each person sees and does only what you allow.",
       "No passwords to manage or reset. People sign in with a link sent to their email."
      ]
     },
     {
      "slug": "verification-settings",
      "group": "Your account",
      "title": "Verification settings",
      "go": "verification-settings",
      "goLabel": "Open Verification settings",
      "intro": "How much proof your company asks for before a fact is treated as settled. Shown to admins and to your agency.",
      "steps": [
       "Open your name, top right, and choose Verification settings.",
       "Choose a level. Light accepts most of what your documents say. Standard accepts website statements and manufacturer specifications and asks a person for advice and policy. Strict accepts nothing as stated and asks two people for every fact.",
       "Choose Advanced to set each rule yourself.",
       "Decide whether your agency may confirm and update facts for you, on a named person's word."
      ],
      "notes": [
       "Changing the level moves facts between Verified and Unverified straight away.",
       "Contradictions always need a person, at every level.",
       "Facts quoted from outside bodies are never accepted automatically."
      ],
      "why": [
       "Set how careful the system is to match how your company works, from light touch to two people on every fact.",
       "A small team is not buried in checks; a regulated business can require proof for everything.",
       "If your agency looks after this for you, one switch lets them record decisions on your word."
      ]
     },
     {
      "slug": "billing",
      "group": "Your account",
      "title": "Billing",
      "go": "billing",
      "goLabel": "Open Billing",
      "intro": "What your plan holds, how much of it you use, and whether payment is in order. Shown to admins, and to your agency when the agency pays.",
      "steps": [
       "Open your name, top right, and choose Billing.",
       "Your plan shows whether the subscription is active and when the next payment is due.",
       "What you use shows each limit beside what you hold now: markets, product lines, approved product pages, questions tracked each week, and product lines followed in depth.",
       "Additions to your plan lists everything added to the subscription, with the date, the amounts and who confirmed it."
      ],
      "notes": [
       "A limit is met when something new is made. A product line is counted at Set-up, a product page when it is approved, a question when it is added.",
       "Nothing you already hold is removed because of a limit or a missed payment.",
       "If a payment fails we try it again, and everything keeps running for seven days while you put it right.",
       "After that, scheduled work pauses. You can still sign in and read everything. Work starts again when payment is made.",
       "If your agency pays, the plan is theirs to change. Ask them."
      ],
      "why": [
       "See what you are paying for and how much of it you use.",
       "Know before you reach a limit, not after.",
       "A missed payment pauses new work. It never costs you what is already there."
      ]
     },
     {
      "slug": "forum-list",
      "group": "Forum tracking",
      "title": "Forum list",
      "go": "forum-list",
      "goLabel": "Open the Forum list",
      "why": [
       "You find the conversations where a helpful reply from your team puts your expertise in front of people with exactly the problem you solve.",
       "You spend minutes, not hours: the searching, reading and filtering are done, and each conversation says why it is worth a look.",
       "Each forum's posting rules are one click away, so your team replies in a way the forum welcomes.",
       "The list learns from your marks, so the same kind of irrelevant conversation stops coming back."
      ],
      "intro": "A list of conversations on forums and Reddit where someone is asking about a problem your products address and a person at your company could add something useful.",
      "steps": [
       "Start on To look at. The conversations most worth a look are first: still open, and flagged where they name you, carry a wrong answer or rank on Google.",
       "Read the question and the difficulty behind it. Use the pain point filter to see one kind of problem at a time.",
       "Before you reply anywhere, click the question mark beside the forum's name and read its posting rules and our general guidelines.",
       "Click the title to open the conversation. Reply there yourself, in your own name, saying who you work for.",
       "If you want a start, click Draft a reply. We write a short draft from your accepted facts, and only for the conversation you picked. It takes about a minute. Change it as you like, copy it, and post it yourself.",
       "A draft names none of your products unless you tick This reply may name our products. Tick Use this choice for every draft on this forum to keep that as your rule for the forum. It starts off for every forum.",
       "The first reply your company makes in a conversation opens with a line saying who you work for. Someone at your company can change that line from the same window.",
       "Some forums turn automated readers away, so a conversation may say it rests on the search result alone. Click Add what the page says and paste the page, or use the Send to VeroContext bookmark button. It is then sorted again from the full text in the next morning run.",
       "Come back and click I have replied. If it was not worth it, click Not relevant and pick a reason. The reasons teach the list what to leave out.",
       "Filtered out by us shows what we removed and why. If we got one wrong, put it back."
      ],
      "notes": [
       "We never post anything, and nobody at your agency can mark a conversation as replied to. Only someone at your company replies. Your agency can ask for a draft and edit it for you.",
       "We write no draft when your facts do not answer the question, and we say so. Every sentence of a draft rests on a fact you have accepted, and the facts are listed under it.",
       "Be useful first. A reply that answers the question earns more trust than one that mentions a product.",
       "Closed or quiet conversations are hidden unless you untick Still open only.",
       "When you have marked a few conversations not relevant, we look for what they have in common and suggest a rule, for example leaving out one forum. Suggested rules appear at the top of Marked not relevant. Nothing is filtered by a rule until you accept it, and you can say no."
      ]
     },
     {
      "slug": "how-the-list-is-made",
      "group": "Forum tracking",
      "title": "How the list is made",
      "go": "how-the-list-is-made",
      "goLabel": "Open How the list is made",
      "why": [
       "You can see why each conversation is on your forum list, so you can trust it enough to act on it.",
       "You can see what was filtered out and why, so nothing useful is lost without a reason.",
       "You can spot a weak link, such as a missing product name or pain point, and ask for it to be fixed."
      ],
      "intro": "The forum list is the end of a chain of steps. This page shows each step in order with its inputs and how many conversations it leaves.",
      "steps": [
       "Read from the top. Steps 1 to 3 are what we know about you: the company description, the names we listen for and the pain points.",
       "Step 4 is where we look. Open the folded lists to see the actual questions, topics and communities.",
       "Steps 5 to 9 are the filters. Each shows how many conversations it set aside and why.",
       "Step 10 is the list itself. Use Open the forum list at the top to go to it.",
       "Step 11 shows what the list has learned from your own marks."
      ],
      "notes": [
       "The numbers are from the last daily scan, shown at the top.",
       "We never post anything. The list shows where a person at your company could usefully reply.",
       "If a name, a pain point or a community is missing, tell your agency or use the help box below.",
       "The list is refreshed every morning. New conversations come from the forums' own feeds and from Reddit each day. The full set of searches is run when you or your agency ask for it."
      ]
     },
     {
      "slug": "learning",
      "group": "Operator",
      "operator": true,
      "title": "Learning",
      "go": "system/learning",
      "goLabel": "Open Learning",
      "why": [
       "You can see what is being recorded for learning across companies, and since when.",
       "You can see what is not recorded yet, so a gap is known before it is needed.",
       "You can see how often our own extraction and scoring are corrected by a person."
      ],
      "intro": "One page of plain tables for the operator. It shows what is recorded for learning across companies, the anonymised totals, and our own error rates. No customer sees it.",
      "steps": [
       "Read What is recorded first. Each line shows where the item is kept, how many rows there are and the earliest one.",
       "Read What is not recorded next. Each line says why.",
       "The totals come after. The bad numbers are first: wrong, then missing, then right. Every line shows how many answers and how many companies it rests on.",
       "A line that rests on fewer than 5 companies or fewer than 200 answers shows counts and the words too few to read. No percentage is shown for it.",
       "Our own error rates show how many proposed facts people edited or rejected, and how many verdicts and causes a person overrode.",
       "The last line shows when the totals were last built and what tagging cost since the run before."
      ],
      "notes": [
       "Only real companies count in the totals. Test, demo and fixture companies and free checks never do.",
       "The totals hold counts only: no company, no names and no text. A closed month is never rebuilt, so it stays when a company leaves.",
       "A tag or verdict is never overwritten. A correction is a new row that points at the old one.",
       "Nothing on this page is shown to a customer, published or exported without Adrian's go.",
       "Pooling one company's text with another's is not built. The setting for it is off."
      ]
     },
     {
      "slug": "stalled-work",
      "group": "Operator",
      "operator": true,
      "title": "Stalled and failed work",
      "go": "system/signups",
      "goLabel": "Open Sign-ups",
      "intro": "A list, in red, of free checks and paying companies' set-ups where work has stopped. It exists so that nobody watches a spinner over work that is not moving.",
      "steps": [
       "Open System, then Sign-ups. The list is the first panel. Paying companies are at the top.",
       "Read what happened: the worker stopped part-way, the job was due and nothing took it, the next stage was never queued, it has run past its longest time, or it failed.",
       "Read how long and the last error.",
       "Press Retry to queue that stage again. The line leaves the list. If it stalls again it comes back."
      ],
      "notes": [
       "Each stage has an expected time and a longest time. Past the expected time the person's page says it is taking longer than usual. Past the longest time it counts as stalled.",
       "A stalled stage of a free check is tried once more by itself. If it stalls again it is marked failed and the later stages run.",
       "A job that nothing has picked up is reported, not failed: it usually means the job worker is not running.",
       "Nothing is ever stopped or failed for a paying company. A job whose worker died is put back in the queue and you are told at once.",
       "You are told once for each check or set-up by Telegram, not once a retry.",
       "The person is emailed once if results will be late or partial. That email needs its wording approved and the free check's emails switched on."
      ],
      "why": [
       "You hear about stopped work before the customer writes in.",
       "A paying customer's set-up is flagged the moment it stops moving."
      ]
     },
     {
      "slug": "first-finding",
      "group": "Operator",
      "operator": true,
      "title": "The first finding, and its limits",
      "go": "system/signups",
      "goLabel": "Open Sign-ups",
      "intro": "The quick read that runs when someone presses the button on the sign-up page. The aim is one true finding about their own website inside 60 seconds.",
      "steps": [
       "Open System, then Sign-ups, and read First finding.",
       "Median and worst are the seconds from the button to the first finding reaching the page.",
       "Quick reads today shows today's count against the day's ceiling, and what they cost."
      ],
      "notes": [
       "A fact is a sentence copied from the page. It is shown only if those words are on that page and a second look agrees it is a real statement.",
       "A contradiction is shown only if both sentences are on their pages and a second look agrees they are about the same thing and disagree.",
       "A quick read needs a passed Turnstile check. With no Turnstile key set, none can start from the form.",
       "Limits: one for each website, a number a day from one visitor address, a ceiling a day across everyone, a page limit and a cost limit for each read. You are told once when the day's ceiling is reached.",
       "When a limit refuses a quick read the sign-up is still taken and the link is still sent. The full check is not affected.",
       "A quick read never uses up a website's one full check.",
       "Someone can run a quick read on a website that is not theirs and see up to three public facts from it. Nothing private is shown and no sign-in is given.",
       "The setting quick_show_at_once turns the display off. Then nothing shows until the link is clicked."
      ],
      "why": [
       "A person sees something true about their own site before they open their email."
      ]
     },
     {
      "slug": "return-emails",
      "group": "Operator",
      "operator": true,
      "title": "Return emails after an abandoned Checkout",
      "go": "system/signups",
      "goLabel": "Open Sign-ups",
      "intro": "Someone who reached Stripe's page and left can be sent a link that takes them back to where they were. The switch is checkout_return_emails and it is off.",
      "steps": [
       "Open System, then Sign-ups, and read After an abandoned Checkout.",
       "The counts show how many reached Checkout, left, were emailed, came back and subscribed."
      ],
      "notes": [
       "Two emails at most: one an hour after, one the next day. None to anyone who has subscribed, unsubscribed, bounced or come back.",
       "The link belongs to one person, works once and lasts 7 days. Opening it shows a button; pressing the button uses it. Programs that scan email open links, so opening alone uses nothing.",
       "A person with a finished free check is signed in and lands on their results. Nothing is run again.",
       "A person with no company yet gets a fresh Checkout on the same sign-up record. An old Checkout is never reused. If their email matches the website they are also offered the free check.",
       "A used or expired link asks them to sign in by email.",
       "Each email has one-click unsubscribe and the company footer.",
       "By default they go only to people who ticked the product news box. The setting return_news_only changes that. Whether they count as marketing email is a question for the solicitor.",
       "We do not hear the moment someone closes Stripe's page. Left means they reached Checkout and had not paid an hour later."
      ],
      "why": [
       "A person who meant to subscribe gets back in without filling in the form again."
      ]
     }
    ];
    function helpPage() {
      var isOp = !!(typeof me !== "undefined" && me && me.platform), sub = route().sub, h = HELP.filter(function (x) { return x.slug === sub && (!x.operator || isOp); })[0];
      function open(slug) { setRoute("help", slug); pane.textContent = ""; helpPage(); window.scrollTo(0, 0); }
      if (!h) {
        $("page-title").textContent = "Help";
        pane.appendChild(el("p", "lead", "One page for each page and tab. Each starts with what the page does for you, then shows how to use it."));
        var groups = [], by = {}; HELP.forEach(function (x) { if (x.operator && !isOp) return; if (!by[x.group]) { by[x.group] = []; groups.push(x.group); } by[x.group].push(x); });
        var grid = el("div", "helpgrid");
        groups.forEach(function (g) { var box = el("div", "helpgroup"); box.appendChild(el("h2", "sect", g)); by[g].forEach(function (x) { var a = el("a", "helpitem"); a.href = "#/help/" + x.slug; a.appendChild(el("b", null, x.title)); a.appendChild(el("span", null, x.intro)); a.addEventListener("click", function (e) { e.preventDefault(); open(x.slug); }); box.appendChild(a); }); grid.appendChild(box); });
        pane.appendChild(grid); askBox(pane, "", "I need more help"); return;
      }
      $("page-title").textContent = h.title;
      var back = el("a", "helpback", "All help"); back.href = "#/help"; back.addEventListener("click", function (e) { e.preventDefault(); open(""); }); pane.appendChild(back);
      var art = el("article", "helpart"); art.appendChild(el("p", "lead", h.intro));
      if ((h.why || []).length) { var wy = el("div", "helpwhy"); wy.appendChild(el("h2", null, "What this does for you")); var wl = el("ul"); h.why.forEach(function (t) { wl.appendChild(el("li", null, t)); }); wy.appendChild(wl); art.appendChild(wy); }
      var vid = el("div", "helpvideo"); if (h.video && /^https:\/\/www\.loom\.com\/(share|embed)\/[a-z0-9]+/i.test(h.video)) { var l = el("a", null, "Watch the short video"); l.href = h.video; l.target = "_blank"; l.rel = "noopener noreferrer"; vid.appendChild(l); } else vid.appendChild(el("span", null, "A short video for this page is on its way."));
      art.appendChild(vid);
      art.appendChild(el("h2", "sect", h.go === "" ? "What each will do" : "How to use it")); var ol = el(h.go === "" ? "ul" : "ol", "helpsteps"); h.steps.forEach(function (t) { ol.appendChild(el("li", null, t)); }); art.appendChild(ol);
      art.appendChild(el("h2", "sect", "Good to know")); var ul = el("ul", "helpsteps"); h.notes.forEach(function (t) { ul.appendChild(el("li", null, t)); }); art.appendChild(ul);
      if (h.go && (manage || ["people", "verification-settings"].indexOf(h.go) < 0)) { var goB = el("a", "btn small", h.goLabel); goB.href = "#/" + h.go; goB.addEventListener("click", function (e) { e.preventDefault(); var p = h.go.split("/"); setRoute(p[0], p[1] || ""); routeGo(); }); var w = el("p", "helpgo"); w.appendChild(goB); art.appendChild(w); }
      var i = HELP.indexOf(h), nav = el("p", "helpnav"); [[i - 1, "Before: "], [i + 1, "Next: "]].forEach(function (x) { var o = HELP[x[0]]; if (!o || (o.operator && !isOp)) return; var a = el("a", null, x[1] + o.title); a.href = "#/help/" + o.slug; a.addEventListener("click", function (e) { e.preventDefault(); open(o.slug); }); nav.appendChild(a); });
      askBox(art, h.slug, "I need more help with this"); art.appendChild(nav); pane.appendChild(art);
    }
    // A question from a Help page. It is answered at once from the manual; if that does not settle it, it becomes a ticket for a person.
    function askBox(into, slug, label) {
      var wrap = el("div", "askwrap"), link = el("button", "textlink asklink", label), form = el("form", "askform"), lab = el("label", null, "What do you need help with?"), ta = document.createElement("textarea"), send = el("button", "btn small", "Ask"), msg = el("span", "note"), out = el("div", "askout");
      link.type = "button"; form.hidden = true; ta.rows = 4; ta.maxLength = 2000; ta.id = "ask-" + (slug || "index"); lab.htmlFor = ta.id; ta.placeholder = "Say what you were trying to do and what happened"; send.type = "submit";
      var row = el("div", "other"); row.appendChild(send); row.appendChild(msg); form.appendChild(lab); form.appendChild(ta); form.appendChild(el("p", "hint", "You get an answer from this manual straight away. If it does not solve it, one more click sends your question to a person.")); form.appendChild(row);
      wrap.appendChild(link); wrap.appendChild(form); wrap.appendChild(out); into.appendChild(wrap);
      link.addEventListener("click", function () { form.hidden = !form.hidden; if (!form.hidden) ta.focus(); });
      function rpc(fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); }
      form.addEventListener("submit", function (e) {
        e.preventDefault(); var q = ta.value.trim(); if (q.length < 5) { ta.focus(); return; }
        send.disabled = true; msg.textContent = ""; msg.className = "note";
        rpc("ask_support", { p_tenant: c.id, p_page: slug, p_question: q }).then(function (r) {
          if (!r.ok || !r.data) { send.disabled = false; msg.textContent = fail(r, "That could not be sent"); msg.className = "note bad"; return; }
          var id = r.data, tries = 0; form.hidden = true; link.hidden = true; out.textContent = "";
          out.appendChild(el("p", "askq", q)); var box = el("div", "askans"), wait = el("p", "hint", "Finding an answer in the manual\u2026"); box.appendChild(wait); out.appendChild(box);
          function person(note) { rpc("settle_support", { p_ticket: id, p_resolved: false }).then(function (x) { acts.textContent = ""; acts.appendChild(el("p", "note" + (x.ok ? "" : " bad"), x.ok ? (note || "") + "Your question has gone to our support team" + (ref ? " as ticket #" + ref : "") + ". We will reply by email." : fail(x, "That could not be sent. Please try again."))); }); }
          var acts = el("div", "other"), ref = 0; out.appendChild(acts);
          (function poll() {
            authed(function (tk) { return call("/rest/v1/support_ticket?select=ref,ai_status,ai_answer&id=eq." + id, null, tk); }).then(function (x) {
              if (!out.isConnected) return; var t = x.ok && x.data && x.data[0]; if (t) ref = t.ref;
              if (t && t.ai_status === "answered") {
                box.textContent = ""; box.appendChild(el("span", "tag wide plain", "Answer from the manual")); box.appendChild(el("p", "askbody", t.ai_answer));
                var yes = el("button", "btn small ghost", "That answered it"), no = el("button", "textlink", "This did not resolve my problem"); yes.type = no.type = "button";
                yes.addEventListener("click", function () { rpc("settle_support", { p_ticket: id, p_resolved: true }).then(function () { acts.textContent = ""; acts.appendChild(el("p", "note", "Good. Thank you for telling us.")); }); });
                no.addEventListener("click", function () { no.disabled = true; person(""); }); acts.appendChild(yes); acts.appendChild(no); return;
              }
              if ((t && t.ai_status === "failed") || ++tries > 30) { box.textContent = ""; box.appendChild(el("p", "hint", "We could not find an answer straight away.")); person(""); return; }
              setTimeout(poll, 1500);
            }).catch(function () { setTimeout(poll, 3000); });
          })();
        }).catch(function () { send.disabled = false; });
      });
    }
    // ---- System: for the people who run VeroContext. Support tickets from every company.
    function systemPage() {
      var dt = function (t) { return t ? new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : ""; };
      function rpc(fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); }
      $("page-title").textContent = "System"; pane.appendChild(el("p", "lead", "For the people who run VeroContext: support tickets from every company, the background work with what it cost, and what is left with each service the product depends on."));
      var subs = el("div", "subtabs"), list = el("div"), tabs3 = {}, cur = ({ answered: "answered", resolved: "resolved", closed: "closed", jobs: "jobs", services: "services", billing: "billing", signups: "signups", watch: "watch", check: "check", learning: "learning" })[route().sub] || "open";
      [["open", "Open tickets"], ["answered", "Answered automatically"], ["resolved", "Settled by the asker"], ["closed", "Closed"], ["jobs", "Jobs and spend"], ["services", "Services and balances"], ["billing", "Billing"], ["signups", "Sign-ups"], ["watch", "Watch"], ["check", "Statement check"], ["learning", "Learning"]].forEach(function (t) { var b = el("button", "subtab", t[1]), n = el("span", "count", ""); b.type = "button"; b.appendChild(n); b.addEventListener("click", function () { show(t[0]); }); tabs3[t[0]] = { b: b, n: n }; subs.appendChild(b); });
      pane.appendChild(subs); pane.appendChild(list);
      function counts3() { rpc("support_counts", {}).then(function (r) { var d = r.ok && r.data || {}; Object.keys(tabs3).forEach(function (k) { if (k !== "jobs" && k !== "services" && k !== "billing" && k !== "signups" && k !== "watch" && k !== "check" && k !== "learning") tabs3[k].n.textContent = Number(d[k]) ? d[k] : ""; }); });
        if (cur !== "jobs" && cur !== "services") rpc("system_status", {}).then(function (r) { if (r.ok && r.data) badges(r.data); });
        if (cur !== "watch") rpc("system_watch", {}).then(function (r) { if (r.ok && r.data) tabs3.watch.n.textContent = (r.data.open || []).length || ""; }); }
      function learningTab() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("learning_page", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "Learning could not be loaded."))); return; }
          var d = r.data, e = d.errors || {}, st = d.settings || {}, co = d.companies || {}, day = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "nothing yet"; };
          function table(title, heads, rows2, empty, note) {
            var h3 = el("h3", "jh", title); h3.setAttribute("data-vc", "learn-h"); list.appendChild(h3); if (note) list.appendChild(el("p", "hint", note)); if (!rows2.length) { list.appendChild(el("p", "empty", empty)); return; }
            var wrap = el("div", "jwrap"), t = el("table", "jtable"), tr = el("tr"); heads.forEach(function (h) { tr.appendChild(el("th", null, h)); }); t.appendChild(tr);
            rows2.forEach(function (cells) { var r2 = el("tr"); cells.forEach(function (x) { r2.appendChild(el("td", null, x == null ? "" : String(x))); }); t.appendChild(r2); }); wrap.appendChild(t); list.appendChild(wrap);
          }
          var pct = function (row, k) { return row.readable ? row[k + "_pct"] + "%" : ""; };
          list.appendChild(el("p", "hint", "What we record so that answers can be compared across companies. For the operator only: no customer sees this page, and nothing here is published or exported without Adrian's go. Companies: " + (co.real || 0) + " real, " + (co.test || 0) + " test, " + (co.fixture || 0) + " fixture, " + (co.demo || 0) + " demo. " + (d.counted || 0) + " count in the totals; " + (d.excluded || 0) + " switched out. Pooling text across companies is " + (st.pool_text ? "ON" : "off") + "."));
          table("What is recorded", ["Item", "Kept in", "Rows", "Since"], (d.recorded || []).map(function (x) { return [x.item, x.store, x.rows, day(x.since)]; }), "Nothing is recorded.");
          table("What is not recorded yet", ["Item", "Why"], [
            ["A reply that was later removed", "Seen only when a person says so. The tracker's ordinary reading does not tell a removed reply from an edited conversation."],
            ["Why a reply was not used", "Kept when a person gives a reason. No screen asks for one yet, so most rows will have none."],
            ["Before-and-after readings", "A reading is stored only with both groups. None can be made until a page is placed, a contradiction settled, a fact changed or a reply posted between two runs of answers."],
            ["Changes made before 30 December 2026", "Only what the tables already dated: pages placed and contradictions settled. Earlier fact edits were not dated."],
            ["Confidence on verdicts before 30 December 2026", "The scorer was not asked for one. Those rows carry the model and prompt version and no confidence."],
            ["Human decisions on facts before 30 December 2026", "Only confirmations were kept. Edits and rejections were not, so the error rate below starts from that day."],
            ["Verdict overrides", "The record takes them. No screen lets a person override a verdict yet."],
            ["Country at sign-up, retention deletion", "Not built. Reported with sign-up."]], "");
          var tot = d.totals || [], G = { all: "All answers", assistant: "By assistant", trade: "By trade category", fact_kind: "By kind of fact", cause: "By cause, wrong and missing answers only", assistant_fact_kind: "By assistant and kind of fact" };
          list.appendChild(el("h2", "sect", "Anonymised totals"));
          list.appendChild(el("p", "hint", "Counts by month. No company, no names, no text. A percentage is shown only for a line resting on at least " + (st.min_companies || 5) + " companies and " + (st.min_answers || 200) + " answers. The bad numbers come first."));
          if (!tot.length) list.appendChild(el("p", "empty", "No totals have been built yet."));
          Object.keys(G).forEach(function (g) {
            var rows2 = tot.filter(function (x) { return x.grain === g; }); if (!rows2.length) return;
            var isCause = g === "cause";
            table(G[g], ["Month", "Group", "Wrong", "Missing"].concat(isCause ? [] : ["Right", "Not scored"]).concat(["Answers", "Companies", "Share wrong", "Share missing"]).concat(isCause ? [] : ["Share right"]).concat([""]), rows2.map(function (x) {
              var name = [x.trade, x.assistant, x.fact_kind, x.cause].filter(Boolean).join(" \u00b7 ").replace(/_/g, " ") || "all";
              return [new Date(x.period + "T12:00:00Z").toLocaleDateString("en-GB", { month: "short", year: "numeric" }), name, x.wrong, x.missing].concat(isCause ? [] : [x.right, x.unscored]).concat([x.answers, x.companies, pct(x, "wrong"), pct(x, "missing")]).concat(isCause ? [] : [pct(x, "right")]).concat([x.readable ? "" : "too few to read"]);
            }), "");
          });
          var decided = Number(e.facts_decided_by_people) || 0, vj = Number(e.verdicts_judged) || 0, cj = Number(e.causes_judged) || 0, share = function (n, of) { return of ? (Math.round(1000 * n / of) / 10) + "%" : "nothing to divide by"; };
          table("Our own error rates", ["Measure", "Count", "Of", "Share"], [
            ["Proposed facts a person edited before accepting", e.facts_edited || 0, decided + " decided by a person", share(Number(e.facts_edited) || 0, decided)],
            ["Proposed facts a person rejected", e.facts_rejected || 0, decided + " decided by a person", share(Number(e.facts_rejected) || 0, decided)],
            ["Verdicts a person overrode", e.verdicts_overridden || 0, vj + " verdicts given by a model", share(Number(e.verdicts_overridden) || 0, vj)],
            ["Causes a person overrode", e.causes_overridden || 0, cj + " causes given by a rule or a model", share(Number(e.causes_overridden) || 0, cj)],
            ["Kinds of fact a person overrode", e.kinds_overridden || 0, "", ""]], "", "Real companies only. Facts accepted by the company's own rule with no person involved (" + (e.facts_accepted_by_rule || 0) + ") are left out of the first two lines. Counted since " + day(e.since) + ".");
          var lr = d.last_run;
          table("The totals job", ["Last run", "Months built", "Lines", "Answers", "Companies", "Replies seen to draw a response", "Tagging cost since the run before", "Tagging cost in all"], lr ? [[new Date(lr.at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), lr.periods, lr.cells, lr.answers, lr.companies, lr.replies_seen, "$" + Number(lr.usd).toFixed(4), "$" + Number(d.tagging_usd).toFixed(4)]] : [], "The totals job has not run yet.", "Runs once a day. Building the totals costs nothing: it is counting. The cost shown is the tagging that feeds it.");
          var bm = d.benchmark || {};
          list.appendChild(el("p", "hint", "Free check counts kept for the benchmark: " + (bm.sites || 0) + " sites, of which " + (bm.test_sites || 0) + " were our own tests."));
        });
      }
      function checkTab() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("judge_next", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "The measurements could not be loaded."))); return; }
          var d = r.data, rows = d.rows || [], names = {};
          rows.forEach(function (x) { Object.keys(x.verdicts || {}).forEach(function (m) { names[m] = 1; }); }); names = Object.keys(names).sort();
          list.appendChild(el("p", "hint", "Every sentence on a fact page is read by two models that did not write it. A sentence stands only if both say its facts state it. One that is refused goes back to the writer once, with the reason, and the rewrite is read again. This page measures how good those two readers are. Your rulings are the only measure that settles it: a model's reading of a model is a guide."));
          var p1 = el("div", "panel"); p1.appendChild(el("h2", null, "How the readers did")); list.appendChild(p1);
          function score(label, okOf) {
            var out = [];
            [["label", "you"], ["reading", "a third model's reading"]].forEach(function (t) {
              var w = rows.filter(function (x) { return x[t[0]] !== null && x[t[0]] !== undefined && okOf(x.verdicts || {}) !== null; }); if (!w.length) return;
              var bad = w.filter(function (x) { return !x[t[0]]; }), good = w.filter(function (x) { return x[t[0]]; });
              out.push("Against " + t[1] + ", on " + w.length + " sentences: let through " + bad.filter(function (x) { return okOf(x.verdicts); }).length + " of " + bad.length + " unsupported; refused " + good.filter(function (x) { return !okOf(x.verdicts); }).length + " of " + good.length + " sound.");
            });
            var pl = (d.planted_rows || []).filter(function (v) { return okOf(v) !== null; });
            if (pl.length) out.push("Caught " + pl.filter(function (v) { return !okOf(v); }).length + " of " + pl.length + " faults we planted.");
            var row = el("div", "svc"), a = el("div"); a.appendChild(el("b", null, label)); out.forEach(function (t) { a.appendChild(el("p", "hint", t)); }); if (!out.length) a.appendChild(el("p", "hint", "Nothing to measure against yet.")); row.appendChild(a); p1.appendChild(row);
          }
          if (names.length > 1) score("Both together (what the pages use)", function (v) { for (var i = 0; i < names.length; i++) { if (!v[names[i]]) return null; if (!v[names[i]].ok) return false; } return true; });
          names.forEach(function (m) { score(m + " alone", function (v) { return v[m] ? v[m].ok : null; }); });
          p1.appendChild(el("p", "hint", "The sentences the third model read are not a fair sample: every sentence the two readers disagreed on was read, and under half of the rest. Planted faults are easy ones."));
          var p2 = el("div", "panel"); p2.appendChild(el("h2", null, "Your ruling: " + (d.ruled || 0) + " of " + (d.written || 0) + " sentences")); list.appendChild(p2);
          var n = d.next;
          if (!n) { p2.appendChild(el("p", "hint", d.written ? "You have ruled on every sentence." : "No sentences have been collected yet.")); return; }
          p2.appendChild(el("p", "hint", "Do the facts below state everything this sentence says? A plain rewording counts. Saying less than the facts is fine. Anything added does not: a benefit, a purpose, an audience, a setting, a fact about a different product or version."));
          p2.appendChild(el("p", "hint", n.company + ": " + n.product + (n.section ? ". Part of the page: " + n.section : "")));
          var b = el("p", "judged"); b.appendChild(el("b", null, n.kind === "PROBLEM" ? "Problem and answer: " : "")); b.appendChild(document.createTextNode(n.body)); p2.appendChild(b);
          var ul = el("ul", "facts"); (n.facts || []).forEach(function (f) { ul.appendChild(el("li", null, f)); }); p2.appendChild(ul);
          var bar = el("p", "svcnow"), said = el("span", "hint", "");
          [["The facts state it", true], ["Not stated", false]].forEach(function (t) { var bt = el("button", "btn small", t[0]); bt.type = "button"; bar.appendChild(bt); bar.appendChild(document.createTextNode(" "));
            bt.addEventListener("click", function () { bar.querySelectorAll("button").forEach(function (x) { x.disabled = true; });
              rpc("judge_rule", { item: n.id, stated: t[1] }).then(function (r2) { if (!r2.ok) { said.textContent = " " + fail(r2, "That could not be saved."); bar.querySelectorAll("button").forEach(function (x) { x.disabled = false; }); return; } checkTab(); }); }); });
          bar.appendChild(said); p2.appendChild(bar);
        });
      }
      function signupTab() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("signup_counts", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "Sign-ups could not be loaded."))); return; }
          var d = r.data, sw = d.switches || {}, rd = d.ready || {}, pe = d.people || {}, se = d.sent || {}, cp = rd.copy || {};
          list.appendChild(el("p", "hint", "People who gave us their details on verocontext.com, and the emails sent to them. Counts only: no address is shown here. Each switch is changed on the server, on Adrian's word, never from this page."));
          function tbl(title, rows) { var p = el("div", "panel"); list.appendChild(p); p.appendChild(el("h2", null, title)); var tb = el("table", "spec"); rows.forEach(function (x) { var tr = el("tr"); tr.appendChild(el("th", null, x[0])); var td = el("td", x[2] ? "bad" : null, String(x[1])); tr.appendChild(td); tb.appendChild(tr); }); p.appendChild(tb); return p; }
          tbl("Switches", [["Early-access emails", sw.early_access_sequence ? "ON" : "Off"], ["Free check sign-up", sw.signup_open ? "ON" : "Off"], ["Paid sign-up", sw.signup_paid_open ? "ON" : "Off"], ["Test addresses that may use sign-up while it is closed", d.test_addresses || 0]]);
          var word = function (st) { return cp[st] === "approved" ? "Approved" : cp[st] === "drafted" ? "Drafted, not approved" : "Not written"; };
          tbl("Before anything can be sent", [["Terms and privacy policy published", rd.terms ? "Yes" : "No", !rd.terms], ["A sending address", rd.from ? "Set" : "Not set", !rd.from], ["A reply address that is read", rd.reply_to ? "Set" : "Not set", !rd.reply_to],
            ["First email: confirm the address", word("confirm"), cp.confirm !== "approved"], ["Second email: the problem", word("problem"), cp.problem !== "approved"], ["Third email: the product and the offer", word("offer"), cp.offer !== "approved"]]);
          tbl("People", [["Recorded", pe.recorded || 0], ["From early access", pe.early_access || 0], ["From the sign-up page", pe.signup || 0], ["On the list before there were terms (sent nothing)", pe.before_terms || 0], ["Accepted the terms", pe.accepted || 0], ["Confirmed their address", pe.confirmed || 0],
            ["Asked for product news", pe.news || 0], ["Unsubscribed", pe.unsubscribed || 0], ["Bounced", pe.bounced || 0]]);
          tbl("Emails sent", [["First: confirm the address", se.confirm || 0], ["Second: the problem", se.problem || 0], ["Third: the product and the offer", se.offer || 0]]);
          var wp = el("div"); wp.setAttribute("data-vc", "signup-watch"); list.appendChild(wp);
          rpc("signup_watch", {}).then(function (wr) {
            if (!wr.ok || !wr.data || !wp.isConnected) return; var w = wr.data, q = w.quick || {}, rt = w.returns || {}, sl = w.stalls || [];
            var sp = el("div", "panel" + (sl.length ? " warn" : "")); sp.setAttribute("data-vc", "stalls"); wp.appendChild(sp); sp.appendChild(el("h2", null, "Stalled and failed"));
            sp.appendChild(el("p", "hint", "Free checks and paying companies' set-ups where a stage has stopped, was never picked up, or failed. Paying companies are first. You are told once for each by Telegram."));
            if (!sl.length) sp.appendChild(el("p", "empty", "Nothing is stalled or failed."));
            else { var tb = el("table", "spec"), hr = el("tr"); ["Company", "Stage", "What happened", "How long", "Last error", ""].forEach(function (x) { hr.appendChild(el("th", null, x)); }); tb.appendChild(hr);
              var WHAT = { no_heartbeat: "Its worker stopped part-way", not_picked_up: "Due, and nothing took it", not_queued: "Never queued", too_long: "Running past its longest time", failed: "Failed" };
              sl.forEach(function (x) { var tr = el("tr"), m = Math.round((x.seconds || 0) / 60);
                tr.appendChild(el("td", "bad", x.company + (x.paying ? " \u00b7 PAYING CUSTOMER" : x.free_check ? " \u00b7 free check" : "")));
                tr.appendChild(el("td", null, x.stage)); tr.appendChild(el("td", "bad", (WHAT[x.what] || x.what) + (x.failed ? ", marked failed" : x.retried ? ", tried once more" : "")));
                tr.appendChild(el("td", null, m < 1 ? "Under a minute" : m + (m === 1 ? " minute" : " minutes"))); tr.appendChild(el("td", null, x.error || ""));
                var td = el("td"), b = el("button", "btn ghost", "Retry"); b.type = "button"; b.addEventListener("click", function () { b.disabled = true; rpc("stall_retry", { p_id: x.id }).then(function (rr) { b.textContent = rr.ok && rr.data && rr.data.ok ? "Queued again" : "Could not retry"; }); }); td.appendChild(b); tr.appendChild(td); tb.appendChild(tr); });
              sp.appendChild(tb); }
            var sec = function (v) { return v == null ? "No reading yet" : v + " seconds"; };
            tbl("First finding", [["Aim", q.aim + " seconds from the button"], ["Median", sec(q.median), q.median > q.aim], ["Worst", sec(q.worst), q.worst > q.aim], ["Readings", (q.n || 0) + " (" + (q.tests || 0) + " tests among all quick reads)"],
              ["Over the aim", q.over || 0, q.over > 0], ["Ended with nothing to show", q.no_finding || 0], ["Quick reads today, against the ceiling", (q.today || 0) + " of " + q.ceiling + (q.ceiling_reached ? " \u00b7 CEILING REACHED" : ""), !!q.ceiling_reached],
              ["Spent on quick reads today", "$" + Number(q.today_cost || 0).toFixed(4) + " (limit $" + Number(q.cost_limit).toFixed(2) + " a read)"], ["From one visitor address a day", q.per_network], ["Shown at once in the browser", q.show_at_once ? "Yes" : "No: nothing shows until the link is clicked"],
              ["Turnstile check on the form", q.turnstile ? "Set" : "Not set: no quick read can start from the form", !q.turnstile]]); wp.appendChild(list.lastChild);
            tbl("After an abandoned Checkout", [["Return emails", rt.switch ? "ON" : "Off"], ["Sent only to people who ticked product news", rt.news_only ? "Yes" : "No"], ["Reached Checkout", rt.reached || 0], ["Left without paying", rt.left || 0], ["Emailed", rt.emailed || 0], ["Came back", rt.came_back || 0], ["Subscribed", rt.subscribed || 0], ["Subscribed after an email", rt.subscribed_after_email || 0]]); wp.appendChild(list.lastChild);
          });
          var fp = el("div", "panel"); fp.setAttribute("data-vc", "free-checks"); list.appendChild(fp); fp.appendChild(el("h2", null, "Free checks")); fp.appendChild(el("p", "hint", "Each company read once from a sign-up. A free check stops at its cost stop: it finishes the stage in hand and shows what it has. Came back is how many separate times the person has looked."));
          rpc("free_checks", {}).then(function (fr) {
            var rows = fr.ok && fr.data || []; if (!rows.length) { fp.appendChild(el("p", "empty", "None yet.")); return; }
            var tb = el("table", "spec"), hr = el("tr"); ["Company", "State", "Cost against its stop", "Found", "Came back", "Kept until"].forEach(function (x) { hr.appendChild(el("th", null, x)); }); tb.appendChild(hr);
            rows.forEach(function (x) { var tr = el("tr"), k = x.counts || {}, day = function (v) { return v ? new Date(v).toLocaleDateString(undefined, { day: "numeric", month: "short" }) : ""; };
              tr.appendChild(el("td", null, x.company + " (" + x.host + ")" + (x.test ? " · test" : "")));
              tr.appendChild(el("td", x.state === "stopped" || x.state === "failed" ? "bad" : null, (x.subscribed_at ? "Subscribed " + day(x.subscribed_at) : x.state === "queued" ? "Queued for " + day(x.start_after) : x.state === "running" ? "Running: " + (x.stage || "") : x.state === "stopped" ? "Stopped at its cost stop" : x.state === "done" ? "Done " + day(x.finished_at) : x.state)));
              tr.appendChild(el("td", Number(x.cost) >= Number(x.stop) ? "bad" : null, "$" + Number(x.cost).toFixed(2) + " of $" + Number(x.stop).toFixed(2)));
              tr.appendChild(el("td", null, k.facts === undefined ? "" : k.facts + " facts, " + (k.contradictions_inside + k.contradictions_outside) + " contradictions, " + k.outside_sources + " outside sources, " + k.conversations + " conversations, " + k.pain_points + " pain points"));
              tr.appendChild(el("td", null, x.visits ? x.visits + (x.visits === 1 ? " time" : " times") + ", last " + day(x.seen_at) : "Not yet"));
              tr.appendChild(el("td", null, day(x.keep_until))); tb.appendChild(tr); });
            fp.appendChild(tb);
          });
        });
      }
      function billingTab() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("billing_overview", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "Billing could not be loaded."))); return; }
          var d = r.data, s = d.settings || {}, rows = d.companies || [], usd = function (x) { return x === null || x === undefined ? "none" : "$" + Number(x).toFixed(2); };
          tabs3.billing.n.textContent = rows.filter(function (x) { return !x.runs || x.cost_level === "over"; }).length || "";
          list.appendChild(el("p", "hint", "Who pays for each company, what its plan holds, and what it has cost us this month against its ceiling. The ceiling never stops a company: past it the row turns red and you are told once. Only payment status and the daily cap stop paid work."));
          var p1 = el("div", "panel"); list.appendChild(p1);
          p1.appendChild(el("h2", null, d.paying + " paying, " + d.free + " billed to nobody, " + d.overdue + " overdue or retrying, " + d.stopped + " stopped"));
          var tb = el("table", "spec"), hr = el("tr"); ["Company", "Billed to", "State", "Use against limits", "Cost this month", "Ceiling", "Most spent on"].forEach(function (x) { hr.appendChild(el("th", null, x)); }); tb.appendChild(hr);
          var words = { free: "Not billed", active: "Active", ending: "Ending", retrying: "Payment retrying", overdue: "Overdue", ended: "Ended", not_started: "First payment not made" };
          rows.forEach(function (x) {
            var tr = el("tr"), lim = x.limits || {}, use = x.use || {}, of = function (k, w) { return w + " " + (use[k] || 0) + " of " + (lim[k] === null || lim[k] === undefined ? "no limit" : lim[k]); };
            var state = (words[x.state] || x.state) + (x.runs ? "" : ". PAUSED: " + x.why) + (x.state === "retrying" && x.grace_until ? ", runs until " + dt(x.grace_until) : "") + (x.state === "ending" && x.ends_on ? " on " + dt(x.ends_on) : "") + (x.stale ? ". Our copy is stale; kept running" : "");
            var cells = [x.name, x.billed_to === "nobody" ? "nobody" : x.payer + (x.billed_to === "agency" ? " (agency)" : ""), state, [of("lines", "lines"), of("product_pages", "pages"), of("questions_week", "questions"), of("deep_lines", "deep lines"), of("markets", "markets")].join(" \u00b7 "),
              usd(x.month_cost) + (x.cost_level === "warn" ? " (nearing the ceiling)" : x.cost_level === "over" ? " (past the ceiling)" : ""), usd(x.ceiling), (x.top_steps || []).map(function (z) { return z.step + " " + usd(z.usd); }).join(", ")];
            cells.forEach(function (v, i) { var td = el("td", null, v); if ((i === 2 && !x.runs) || (x.cost_level === "over" && (i === 0 || i === 4))) td.className = "bad"; tr.appendChild(td); });
            tb.appendChild(tr); });
          p1.appendChild(tb);
          p1.appendChild(el("p", "hint", "Settings: " + s.grace_days + " days of grace after a failed payment. A subscription copy is stale after " + s.stale_days + " days without a read from Stripe, and a stale copy never stops a company. Monthly cost ceilings: " + usd(s.ceiling_base_usd) + " base, " + usd(s.ceiling_deep_line_usd) + " a deep line, " + usd(s.ceiling_market_usd) + " a market. You are told at " + Math.round(100 * s.warn_at) + "% and again past the ceiling."));
        });
      }
      function watchTab() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("system_watch", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "The watch could not be loaded."))); return; }
          var d = r.data, open = d.open || []; tabs3.watch.n.textContent = open.length || "";
          list.appendChild(el("p", "hint", "Things that have quietly stopped: a document nobody read, an upload stuck part-way, a website not looked at, a schedule that did not run. Looked for every hour" + (d.last_look ? ", last at " + dt(d.last_look) : "") + ". You are told once when something first appears. It clears itself when it is put right."));
          var p1 = el("div", "panel"); p1.appendChild(el("h2", null, open.length ? open.length + " thing" + (open.length === 1 ? "" : "s") + " to look at" : "Nothing has stopped")); list.appendChild(p1);
          open.forEach(function (w) { var row = el("div", "svc"); var a = el("div"); a.appendChild(el("b", null, w.company + ": " + w.title)); a.appendChild(el("p", "hint", w.detail)); row.appendChild(a); row.appendChild(el("span", "jstate failed", "since " + dt(w.since))); p1.appendChild(row); });
          var p2 = el("div", "panel"); p2.appendChild(el("h2", null, "Website re-scans")); list.appendChild(p2);
          if (!(d.sites || []).length) p2.appendChild(el("p", "hint", "No company has a website set as a source."));
          (d.sites || []).forEach(function (x) { var row = el("div", "svc"), a = el("div"), res = x.result || {};
            a.appendChild(el("b", null, x.company + ": " + (x.domain || "")));
            a.appendChild(el("p", "hint", x.last_scan ? (res.pages != null ? res.pages + " pages scanned against " + res.n_held + " held: " + res["new"] + " new, " + res.changed + " changed, " + res.missing + " missing, " + (res.facts_sent_back || 0) + " facts sent back to a person, " + ((res.new_pdfs || []).length) + " PDFs we do not hold." + (res.applied === false ? " Nothing was applied." : "") : "Scanned, with no result recorded.") : "Never re-scanned."));
            if (res.held) a.appendChild(el("p", "ckflag bad", res.held));
            (x.problems || []).slice(0, 3).forEach(function (pr) { a.appendChild(el("p", "hint", "Problem: " + pr)); });
            (res.new_pdfs || []).slice(0, 8).forEach(function (u) { var l = el("a", "hlink", u); l.href = u; l.target = "_blank"; l.rel = "noopener noreferrer"; var w = el("p", "hint"); w.appendChild(l); a.appendChild(w); });
            row.appendChild(a); row.appendChild(el("span", "jstate " + (x.last_scan ? "done" : ""), x.last_scan ? dt(x.last_scan) : "never")); p2.appendChild(row); });
          var cl = d.cleared || []; if (cl.length) { var p3 = el("div", "panel"); p3.appendChild(el("h2", null, "Put right in the last 14 days")); cl.forEach(function (w) { p3.appendChild(el("p", "hint", w.company + ": " + w.title + " (from " + dt(w.since) + " to " + dt(w.cleared) + ")")); }); list.appendChild(p3); }
        });
      }
      function badges(d) { var f = Number((d.counts || {}).failed_7d) || 0, b = (d.services || []).filter(function (x) { return x.status !== "ok"; }).length; tabs3.jobs.n.textContent = f || ""; tabs3.services.n.textContent = b || ""; }
      function services() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("system_status", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "The services could not be loaded."))); return; }
          badges(r.data); var ss = r.data.services || [];
          list.appendChild(el("p", "hint", "Every company depends on these. Each is checked once an hour. You are told when a balance falls below its line, has under two weeks left at the recent rate of spend, or a service stops answering. Adding money is always done by a person, at the provider."));
          var again = el("button", "btn small", "Check balances now"), said = el("span", "hint", ""), row = el("p", "svcnow"); again.type = "button"; row.appendChild(again); row.appendChild(said); list.appendChild(row);
          again.addEventListener("click", function () {
            var before = ss.map(function (x) { return x.checked_at; }).sort().pop() || "", tries = 0; again.disabled = true; said.textContent = " Asking each service. This takes up to a minute.";
            rpc("system_check_balances", {}).then(function (r2) {
              if (!r2.ok) { again.disabled = false; said.textContent = " " + fail(r2, "That could not be started."); return; }
              (function wait() { setTimeout(function () { if (mine !== cur || !list.isConnected) return;
                rpc("system_status", {}).then(function (r3) { var now = ((r3.data || {}).services || []).map(function (x) { return x.checked_at; }).sort().pop() || "";
                  if (r3.ok && now > before) { services(); return; } if (++tries < 24) wait(); else { again.disabled = false; said.textContent = " No answer after two minutes. Look under Jobs and spend for a failure."; } }); }, 5000); })();
            });
          });
          if (!ss.length) list.appendChild(el("p", "empty", "No check has run yet."));
          ss.forEach(function (x) {
            var k = el("div", "conflict svc " + x.status), top = el("div", "exttop"), who = el("div", "sigs");
            top.appendChild(el("h3", null, x.label)); who.appendChild(el("span", "jstate " + (x.status === "ok" ? "done" : "failed"), { ok: "Fine", low: "Running low", failed: "Not answering", unknown: "Not checked" }[x.status] || x.status));
            who.appendChild(el("span", "sig", "Checked " + (x.checked_at ? new Date(x.checked_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "never"))); top.appendChild(who); k.appendChild(top);
            k.appendChild(el("p", "svcbal", x.balance == null ? (x.status === "failed" ? "No answer" : "Answering; balance cannot be read") : "$" + Number(x.balance).toFixed(2) + " left"));
            var bits = []; if (x.runway_days != null) bits.push("About " + (x.runway_days > 365 ? "a year or more" : x.runway_days + " days") + " at the recent rate" + (x.daily_usd != null ? " ($" + Number(x.daily_usd).toFixed(2) + " a day)" : ""));
            if (x.low_at != null) bits.push("You are told below $" + Number(x.low_at).toFixed(2)); if (x.spent_30d != null) bits.push("$" + Number(x.spent_30d).toFixed(2) + " spent through the job queue in 30 days");
            if (bits.length) k.appendChild(el("p", "fpain", bits.join(". ") + "."));
            k.appendChild(el("p", "fpain", x.detail)); k.appendChild(el("p", "fpain", "Stops without it: " + x.used_for)); k.appendChild(el("p", "fpain", "Where to add money: " + x.top_up));
            list.appendChild(k);
          });
        }).catch(function () {});
      }
      function jobs() {
        var mine = cur; counts3(); list.textContent = ""; list.appendChild(el("p", "empty", "Loading\u2026"));
        rpc("system_status", {}).then(function (r) {
          if (mine !== cur || !list.isConnected) return; list.textContent = "";
          if (!r.ok || !r.data) { list.appendChild(el("p", "empty", fail(r, "The job list could not be loaded."))); return; }
          var d = r.data, n = d.counts || {}, usd = function (x) { return "$" + Number(x || 0).toFixed(2); };
          badges(d);
          var st = d.selftest, sj = st && st.last_job;
          if (st) { var sb = el("div", "conflict svc " + (sj && sj.state === "failed" || (st.failed || []).length ? "failed" : "ok")), stop = el("div", "exttop"); stop.appendChild(el("h3", null, "Nightly self-test"));
            stop.appendChild(el("span", "jstate " + ((st.failed || []).length || (sj && sj.state === "failed") ? "failed" : "done"), st.of ? st.passed + " of " + st.of + " checks passed" : "Not run yet")); sb.appendChild(stop);
            sb.appendChild(el("p", "fpain", "Every night the whole product runs on a made-up company, then three test people sign in and every page is opened. " + (sj ? "Last run " + new Date(sj.at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) + ": " + (sj.state === "done" ? sj.summary : sj.state === "failed" ? "failed" : sj.state) + "." : "")));
            (st.failed || []).forEach(function (f) { sb.appendChild(el("p", "ckflag bad", f.check + (f.detail ? ": " + f.detail : ""))); }); list.appendChild(sb); }
          var HR = function (hs, wd) { return (wd == null ? "Every day" : ["Sundays", "Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays"][wd]) + " at " + (hs || []).map(function (h) { return (h < 10 ? "0" : "") + h + ":00"; }).join(", ") + " UTC"; };
          var sum = el("div", "jsum");
          [[n.failed_7d || 0, "failed in the last 7 days", n.failed_7d ? "bad" : ""], [n.running || 0, "running now", ""], [n.queued || 0, "waiting to run", ""], [n.done_24h || 0, "finished in the last 24 hours", ""], [usd(d.month_usd), "spent this month, every company", ""],
           [d.waiting_on_provider || 0, (d.waiting_on_provider === 1 ? "search" : "searches") + " paid for and not yet fetched" + (d.oldest_waiting ? ", oldest " + dt(d.oldest_waiting) : ""), ""], [d.unread_documents || 0, "documents waiting more than a day to be read", d.unread_documents ? "bad" : ""]].forEach(function (x) {
            var b = el("div", "jstat " + x[2]); b.appendChild(el("b", null, String(x[0]))); b.appendChild(el("span", null, x[1])); sum.appendChild(b); });
          list.appendChild(sum);
          function table(title, heads, rows2, empty) {
            list.appendChild(el("h3", "jh", title)); if (!rows2.length) { list.appendChild(el("p", "empty", empty)); return; }
            var wrap = el("div", "jwrap"), t = el("table", "jtable"), tr = el("tr"); heads.forEach(function (h) { tr.appendChild(el("th", null, h)); }); t.appendChild(tr);
            rows2.forEach(function (cells) { var r2 = el("tr"); cells.forEach(function (x) { var td = el("td"); if (x && x.nodeType) td.appendChild(x); else td.textContent = x == null ? "" : String(x); r2.appendChild(td); }); t.appendChild(r2); }); wrap.appendChild(t); list.appendChild(wrap);
          }
          function btn(label, args) { var b = el("button", "btn small", label); b.type = "button"; b.addEventListener("click", function () { b.disabled = true; rpc("system_run", args).then(function (x) { if (!x.ok) { b.disabled = false; b.textContent = fail(x, "Not allowed"); return; } jobs(); }); }); return b; }
          table("Failed, and not being tried again", ["Job", "Company", "What", "Tries", "Why it failed", "When", ""], (d.failed || []).map(function (j) { return [j.id, j.company || "", j.kind, j.attempts, j.error, dt(j.finished_at), btn("Try again", { p_retry_job: j.id })]; }), "Nothing has failed in the last 7 days.");
          table("Schedules", ["Company", "Schedule", "When", "Steps", "On", "Last queued", ""], (d.schedules || []).map(function (x) { var c2 = el("span"); c2.appendChild(document.createTextNode(x.name)); if (x.note) { c2.appendChild(el("br")); c2.appendChild(el("small", null, x.note)); } return [x.company, c2, HR(x.at_hours, x.weekday), x.steps, x.enabled ? "Yes" : "No", dt(x.last_queued) || "Never", btn("Run now", { p_schedule: x.id })]; }), "No schedules.");
          table("Spend by day, last 14 days", ["Day", "Spent"], (d.cost_by_day || []).map(function (x) { return [new Date(x.day + "T12:00:00Z").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }), usd(x.usd)]; }), "Nothing spent.");
          table("Spend this month, by company and step", ["Company", "Step", "Spent", "Entries"], (d.cost_by_step || []).map(function (x) { return [x.company || "", x.step, usd(x.usd), x.lines]; }), "Nothing spent this month.");
          table("The last 60 jobs", ["Job", "Company", "What", "State", "Result", "Cost", "Finished"], (d.recent || []).map(function (j) { var st = el("span", "jstate " + j.state, { queued: "Waiting", running: "Running", done: "Done", failed: "Failed", cancelled: "Cancelled" }[j.state] || j.state); return [j.id, j.company || "", j.kind, st, (j.error || j.summary || "") + ((j.problems || []).length ? " (" + j.problems.length + " problem" + (j.problems.length > 1 ? "s" : "") + ": " + j.problems[0] + ")" : ""), Number(j.usd) ? "$" + Number(j.usd).toFixed(3) : "", dt(j.finished_at) || (j.state === "queued" ? "due " + dt(j.run_after) : "")]; }), "No jobs yet.");
        }).catch(function () {});
      }
      function show(k, quiet) { cur = k; Object.keys(tabs3).forEach(function (x) { tabs3[x].b.classList.toggle("on", x === k); }); if (!quiet) setRoute("system", k === "open" ? "" : k); if (k === "jobs") jobs(); else if (k === "services") services(); else if (k === "billing") billingTab(); else if (k === "signups") signupTab(); else if (k === "watch") watchTab(); else if (k === "check") checkTab(); else if (k === "learning") learningTab(); else load(); }
      function load() {
        var mine = cur; counts3(); rpc("support_tickets", { p_status: cur }).then(function (r) {
          if (mine !== cur || !list.isConnected) return; var rows = Array.isArray(r.data) ? r.data : []; list.textContent = "";
          if (!r.ok) { list.appendChild(el("p", "empty", fail(r, "The tickets could not be loaded."))); return; }
          if (!rows.length) list.appendChild(el("p", "empty", cur === "open" ? "No open tickets." : "Nothing here."));
          rows.forEach(function (t) {
            var card = el("div", "conflict"), top = el("div", "exttop"), msg = el("span", "note");
            top.appendChild(el("h3", null, "#" + t.ref)); var who = el("div", "sigs"); if (t.user_email) { var a = el("a", "sig", t.user_email); a.href = "mailto:" + encodeURIComponent(t.user_email).replace("%40", "@") + "?subject=" + encodeURIComponent("Your VeroContext question (#" + t.ref + ")"); who.appendChild(a); }
            if (t.company) who.appendChild(el("span", "sig", t.company)); if (t.page) who.appendChild(el("span", "sig", "Help: " + t.page)); who.appendChild(el("span", "sig", (t.opened_at ? "Opened " + dt(t.opened_at) : "Asked " + dt(t.created_at)))); if (cur === "open") who.appendChild(el("span", "sig" + (t.alerted_at ? "" : " ai"), t.alerted_at ? "Alert sent" : "Alert not sent yet"));
            top.appendChild(who); card.appendChild(top); card.appendChild(el("p", "askq", t.question));
            var d = document.createElement("details"); d.appendChild(el("summary", null, t.ai_status === "answered" ? "The automatic answer they were given" : "No automatic answer was given")); if (t.ai_answer) d.appendChild(el("p", "askbody", t.ai_answer)); card.appendChild(d);
            if (t.note) card.appendChild(el("p", "stands", "Closing note: " + t.note));
            var o = el("div", "other");
            if (cur === "closed") { var re = el("button", "linkish", "Reopen"); re.type = "button"; re.addEventListener("click", function () { act(false, ""); }); o.appendChild(re); }
            else { var note = document.createElement("input"); note.type = "text"; note.placeholder = "Closing note (optional)"; note.maxLength = 1000; note.className = "closenote"; note.setAttribute("aria-label", "Closing note"); var cl = el("button", "btn small", "Close ticket"); cl.type = "button"; cl.addEventListener("click", function () { act(true, note.value); }); o.appendChild(note); o.appendChild(cl); }
            function act(close, n) { card.classList.add("busy"); rpc("close_support_ticket", { p_ticket: t.id, p_close: close, p_note: n }).then(function (x) { card.classList.remove("busy"); if (!x.ok) { msg.textContent = fail(x, "That was not allowed"); msg.className = "note bad"; return; } card.remove(); counts3(); }); }
            o.appendChild(msg); card.appendChild(o); list.appendChild(card);
          });
        }).catch(function () {});
      }
      show(cur, true);
    }

    // ---- External contradictions: where a followed website says something our documents do not.
    function externalConflicts() {
      var dt = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : ""; };
      function rpc(fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); }
      var review = canVerify(), cur = ({ decided: "decided", "to-raise": "raise" })[route().sub] || "open";
      pane.appendChild(el("p", "lead", "Places where a website you follow says something about one of your products that your own documents do not. Either side can be the one that is out of date. If the other site is wrong, it is for you or your agency to ask them to correct it: we never contact them."));
      wordBar();
      var subs = el("div", "subtabs"), list = el("div"), tabO = el("button", "subtab", "To decide"), tabR = el("button", "subtab", "To raise with sites"), tabD = el("button", "subtab", "Decided"); tabO.type = tabR.type = tabD.type = "button"; subs.appendChild(tabO); subs.appendChild(tabR); subs.appendChild(tabD); pane.appendChild(subs); pane.appendChild(list);
      var LAB = { theirs_wrong: "Their site is wrong. It is on the list to raise with them.", ours_wrong: "Ours was wrong. It has been replaced with the right statement.", not_conflict: "Not a real difference." };
      function show(k, quiet) { cur = k; tabO.classList.toggle("on", k === "open"); tabD.classList.toggle("on", k === "decided"); tabR.classList.toggle("on", k === "raise"); if (!quiet) setRoute("external-contradictions", k === "open" ? "" : k === "raise" ? "to-raise" : k); if (k === "raise") raise(); else load(); }
      tabO.addEventListener("click", function () { show("open"); }); tabD.addEventListener("click", function () { show("decided"); }); tabR.addEventListener("click", function () { show("raise"); });
      // The corrections to send to each outside site. We write the note; a person at the company or agency sends it.
      function raise() {
        rpc("external_corrections", { p_tenant: c.id }).then(function (r) {
          if (cur !== "raise" || !list.isConnected) return; var rows = Array.isArray(r.data) ? r.data : [], by = {}, order = []; list.textContent = "";
          if (!r.ok) { list.appendChild(el("p", "empty", "The list could not be loaded just now.")); return; }
          list.appendChild(el("p", "hint", "One list for each site. Copy the note, send it to the site yourself in whatever way they ask for corrections, then mark it as raised. We never contact the site."));
          if (!rows.length) { list.appendChild(el("p", "empty", "Nothing to raise. When you decide that another site is wrong, the correction is added here.")); return; }
          rows.forEach(function (x) { if (!by[x.domain]) { by[x.domain] = []; order.push(x.domain); } by[x.domain].push(x); });
          order.forEach(function (dom) {
            var items = by[dom], todo = items.filter(function (x) { return !x.raised_at; }), card = el("div", "conflict"), top = el("div", "exttop"), msg = el("span", "note"), ul = el("ul", "fixes");
            top.appendChild(el("h3", null, dom)); top.appendChild(el("span", "sig", todo.length ? todo.length + (todo.length === 1 ? " correction to raise" : " corrections to raise") : "All raised")); card.appendChild(top);
            items.forEach(function (x) { var li = el("li"); li.appendChild(el("b", null, x.product || "A product")); if (x.raised_at) li.appendChild(el("span", "sig", "Raised " + dt(x.raised_at)));
              li.appendChild(el("p", null, "Their page says: \u201c" + x.their_quote + "\u201d")); li.appendChild(el("p", null, "Our documents say: " + x.our_statement + (x.our_sources ? " (" + x.our_sources + ")" : "")));
              if (/^https?:\/\//i.test(x.url)) { var a = el("a", null, x.page_title || x.url); a.href = x.url; a.target = "_blank"; a.rel = "noopener noreferrer nofollow"; var w = el("span", "doclinks"); w.appendChild(a); li.appendChild(w); } ul.appendChild(li); });
            card.appendChild(ul);
            var o = el("div", "other"), copy = el("button", "btn small", "Copy the note"), mark = el("button", todo.length ? "btn small ghost" : "linkish", todo.length ? "Mark as raised" : "Mark as not raised"); copy.type = mark.type = "button";
            copy.addEventListener("click", function () {
              var use = todo.length ? todo : items, text = "Hello,\n\nWe are " + c.name + ". Your site lists some of our products, and we have found " + (use.length === 1 ? "a detail that differs" : "some details that differ") + " from our current product documents. Could you correct " + (use.length === 1 ? "it" : "them") + "?\n\n" +
                use.map(function (x, i) { return (i + 1) + ". " + (x.product || "Product") + "\n   Page: " + x.url + "\n   Your page says: \"" + x.their_quote + "\"\n   Our current documents say: " + x.our_statement + (x.our_sources ? "\n   Our source: " + x.our_sources : ""); }).join("\n\n") + "\n\nWe can send the documents if that helps.\n\nThank you,\n";
              (navigator.clipboard ? navigator.clipboard.writeText(text) : Promise.reject()).then(function () { msg.textContent = "Copied. Paste it into an email or the site's own form, and check it before sending."; msg.className = "note"; }, function () { msg.textContent = "Your browser did not allow copying."; msg.className = "note bad"; });
            });
            mark.addEventListener("click", function () { card.classList.add("busy"); rpc("mark_corrections_raised", { p_ids: (todo.length ? todo : items).map(function (x) { return x.id; }), p_raised: !!todo.length }).then(function (x) { card.classList.remove("busy"); if (!x.ok) { msg.textContent = fail(x, "That was not allowed"); msg.className = "note bad"; return; } raise(); }); });
            o.appendChild(copy); if (manage) o.appendChild(mark); o.appendChild(msg); card.appendChild(o); list.appendChild(card);
          });
        }).catch(function () {});
      }
      function load() {
        var mine = cur; rpc("external_conflicts", { p_tenant: c.id, p_status: cur }).then(function (r) {
          if (mine !== cur || !list.isConnected) return; var rows = Array.isArray(r.data) ? r.data : []; list.textContent = "";
          if (!r.ok) { list.appendChild(el("p", "empty", "The list could not be loaded just now.")); return; }
          if (!rows.length) list.appendChild(el("p", "empty", cur === "open" ? "Nothing to decide. Differences appear here after the pages of the sites you follow have been read. Choose which sites to follow under Sources, External sources." : "Nothing decided yet."));
          rows.forEach(function (k) {
            var card = el("div", "conflict"), pair = el("div", "pair"), a = el("div", "side"), b = el("div", "side"), msg = el("span", "note");
            card.appendChild(el("h3", null, k.product || "A product")); card.appendChild(el("p", "why", k.note));
            a.appendChild(el("span", "tag wide", "Your documents")); a.appendChild(el("p", "stmt", k.our_statement)); if (k.our_quote) a.appendChild(el("p", "quote", "\u201c" + k.our_quote + "\u201d")); a.appendChild(el("span", "doc", k.our_sources || "")); 
            b.appendChild(el("span", "tag wide plain", k.their_domain)); b.appendChild(el("p", "stmt", k.their_statement)); b.appendChild(el("p", "quote", "\u201c" + k.their_quote + "\u201d"));
            var w = el("span", "doclinks"); if (/^https?:\/\//i.test(k.their_url)) { var l = el("a", null, "Open their page"); l.href = k.their_url; l.target = "_blank"; l.rel = "noopener noreferrer nofollow"; w.appendChild(l); } b.appendChild(w); b.appendChild(el("span", "doc", (k.their_title || "") + " · read " + dt(k.their_read)));
            pair.appendChild(a); pair.appendChild(b); card.appendChild(pair);
            function decide(choice, right) {
              if (choice === "ours_wrong" && right === undefined) {          // first ask what the right statement is
                if (card.querySelector(".more")) return; var box = el("div", "more"), lab = el("label", null, "What is the right statement? It replaces ours."), ta = document.createElement("textarea"), save = el("button", "btn small", "Replace our statement"), cancel = el("button", "linkish", "Cancel");
                ta.rows = 2; ta.maxLength = 600; ta.placeholder = "Write the full statement, naming the product and the figure"; ta.id = "r" + k.id; lab.htmlFor = ta.id; save.type = cancel.type = "button";
                save.addEventListener("click", function () { if (ta.value.trim().length < 3) { ta.focus(); return; } decide("ours_wrong", ta.value.trim()); }); cancel.addEventListener("click", function () { box.remove(); });
                box.appendChild(lab); box.appendChild(ta); box.appendChild(el("p", "hint", "Write it as you want it to stand, in your own words. Our old statement is retired and this one takes its place, recorded as your answer.")); var bb = el("div", "other"); bb.appendChild(save); bb.appendChild(cancel); box.appendChild(bb); card.insertBefore(box, o.nextSibling); ta.focus(); return;
              }
              if (choice !== "not_conflict" && choice !== "open" && needWord()) { msg.textContent = "Say on whose word you are recording this, at the top of the page."; msg.className = "note bad"; return; }
              card.classList.add("busy"); rpc("decide_external_conflict", { p_conflict: k.id, p_choice: choice, p_on_word_of: word(), p_correct: right || "" }).then(function (x) { card.classList.remove("busy"); if (!x.ok) { msg.textContent = fail(x, "That was not allowed"); msg.className = "note bad"; return; } card.textContent = ""; card.classList.add("done"); card.appendChild(el("p", "note", choice === "open" ? "Moved back to decide." : "Recorded: " + LAB[choice])); counts(); }).catch(function () { card.classList.remove("busy"); });
            }
            var o = el("div", "other");
            if (cur === "decided") { o.appendChild(el("b", "verdict", LAB[k.status] || k.status)); o.appendChild(el("span", "hint", dt(k.decided_at) + (k.on_word_of ? ", on the word of " + k.on_word_of : ""))); if (k.correct_statement) card.insertBefore(el("p", "stands", "Now stands: " + k.correct_statement), pair.nextSibling); }
            if (review) { ((cur === "open") ? [["Their site is wrong", "theirs_wrong", "btn small"], ["Ours is wrong", "ours_wrong", "btn small ghost"], ["Not a real difference", "not_conflict", "linkish"]] : (k.status === "ours_wrong" ? [] : [["Decide again", "open", "linkish"]])).forEach(function (x) { var bt = el("button", x[2], x[0]); bt.type = "button"; bt.addEventListener("click", function () { decide(x[1]); }); o.appendChild(bt); }); }
            o.appendChild(msg); card.appendChild(o); list.appendChild(card);
          });
        }).catch(function () {});
      }
      show(cur, true);
    }

    // ---- External sources: other websites that describe this company's products.
    function externalPage() {
      var nf = function (n) { return Number(n || 0).toLocaleString("en-GB"); };
      var when = function (t) { return t ? new Date(t).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : ""; };
      function rpc(fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); }
      var here = pane, alive = function () { return here.isConnected && here === pane && bar.isConnected; }, poll = null;
      pane.appendChild(el("p", "lead", "Other websites that describe your products: directories, retailers, reviewers and public bodies. We look for them in three ways: the pages AI answers cite when asked about a product, the sites that rank when someone searches for it, and the pages that link to your product pages. You decide which ones to follow. A site you follow is compared with your own documents, and differences will appear under Fact checks."));
      var bar = el("div", "runbar"), dot = el("span", "dot"), txt = el("div", "runtxt"), l1 = el("b"), l2 = el("span", "hint"), side = el("div", "runside"), btn = el("button", "btn small", "Refresh"), left = el("span", "hint");
      btn.type = "button"; txt.appendChild(l1); txt.appendChild(l2); side.appendChild(btn); side.appendChild(left); bar.appendChild(dot); bar.appendChild(txt); bar.appendChild(side); pane.appendChild(bar);
      var subs = el("div", "subtabs"), list = el("div"), msg = el("p", "note"), tabs2 = {}, cur = ({ tracked: "tracked", ignored: "ignored" })[route().sub] || "found", wasRunning = false;
      [["found", "To review"], ["tracked", "Followed"], ["ignored", "Ignored"]].forEach(function (t) { var b = el("button", "subtab", t[1]), n = el("span", "count", ""); b.type = "button"; b.appendChild(n); b.addEventListener("click", function () { show(t[0]); }); tabs2[t[0]] = { b: b, n: n }; subs.appendChild(b); });
      pane.appendChild(subs); pane.appendChild(msg); pane.appendChild(list);
      var add = el("form", "addsrc"), inp = document.createElement("input"), ab = el("button", "btn small", "Follow this site"), an = el("span", "note");
      inp.type = "text"; inp.placeholder = "example.org.uk, or the address of a page"; inp.setAttribute("aria-label", "A website to follow"); inp.maxLength = 500; ab.type = "submit";
      add.appendChild(el("h2", "sect", "Add a site yourself")); add.appendChild(el("p", "hint", "If you know a site that lists your products, add it here. It goes straight to Followed.")); var row = el("div", "tools"); row.appendChild(inp); row.appendChild(ab); row.appendChild(an); add.appendChild(row);
      function status() {
        rpc("external_status", { p_tenant: c.id }).then(function (r) {
          if (!alive()) return; var s = r.ok && r.data;
          if (!s) { l1.textContent = "The status could not be loaded."; return; }
          var run = s.running, last = s.last, rest = Math.max(0, s.allowed - s.used);
          bar.className = "runbar " + (run ? "busy" : last && last.status === "failed" ? "bad" : last ? "ok" : "");
          if (run) { l1.textContent = run.status === "queued" ? "A new search is waiting to start" : "Searching now"; l2.textContent = run.status === "queued" ? "It starts within five minutes and takes about twenty." : (run.step || "Starting") + ". You can leave this page."; }
          else if (last) { var k = last.counts || {}, pr = (last.problems || []).length;
            l1.textContent = last.status === "failed" ? "The last search did not finish" : "Last searched " + when(last.finished_at);
            l2.textContent = last.status === "failed" ? ((last.problems || [])[0] || "") : nf(k.products_searched) + " products searched, " + nf(k.ai_answers) + " with an AI answer. " + nf(k.sites) + " sites found, " + nf(k.new_sites) + " of them new." + (pr ? " " + nf(pr) + (pr === 1 ? " search" : " searches") + " did not come back." : ""); }
          else { l1.textContent = "Not searched yet"; l2.textContent = "Press Refresh to look for sites that describe your products."; }
          var pg = s.pages || {}; if (!run && Number(s.tracked)) l2.textContent += " Of the sites you follow: " + nf(pg.compared) + " pages read and compared, " + nf(pg.waiting) + " waiting, " + nf(pg.not_read) + " could not be read. " + nf(s.differences) + (Number(s.differences) === 1 ? " difference" : " differences") + " to decide under Fact checks.";
          btn.hidden = !s.may_refresh; btn.disabled = !!run || rest < 1; left.textContent = s.may_refresh ? nf(rest) + " of " + nf(s.allowed) + " refreshes left this month" : "";
          ["found", "tracked", "ignored"].forEach(function (k) { tabs2[k].n.textContent = Number(s[k]) ? nf(s[k]) : ""; });
          if (wasRunning && !run) { load(); counts(); } wasRunning = !!run;
          clearTimeout(poll); if (run || Number((s.pages || {}).waiting)) poll = setTimeout(status, run ? 8000 : 30000);
        }).catch(function () {});
      }
      btn.addEventListener("click", function () { btn.disabled = true; rpc("request_external_refresh", { p_tenant: c.id }).then(function (r) { if (!r.ok) { msg.textContent = fail(r, "That was not allowed"); msg.className = "note bad"; } else { msg.textContent = ""; } status(); }); });
      function show(k, quiet) { cur = k; Object.keys(tabs2).forEach(function (x) { tabs2[x].b.classList.toggle("on", x === k); }); if (!quiet) setRoute("external-sources", k === "found" ? "" : k); load(); }
      function load() {
        var mine = cur; rpc("external_list", { p_tenant: c.id, p_status: cur }).then(function (r) {
          if (!alive() || mine !== cur) return; var rows = Array.isArray(r.data) ? r.data : []; list.textContent = "";
          if (!r.ok) { list.appendChild(el("p", "empty", "The list could not be loaded just now.")); return; }
          if (!rows.length) list.appendChild(el("p", "empty", cur === "found" ? "Nothing waiting. Sites found by the next search appear here." : cur === "tracked" ? "You are not following any site yet. Choose Follow on a site under To review, or add one below." : "No ignored sites."));
          rows.forEach(function (s) {
            var card = el("div", "ext"), top = el("div", "exttop"), name = el("a", "extname", s.domain), sig = el("div", "sigs"), acts = el("div", "extacts");
            name.href = "https://" + s.domain + "/"; name.target = "_blank"; name.rel = "noopener noreferrer nofollow";
            function chip(n, one, many, cls) { if (Number(n)) sig.appendChild(el("span", "sig " + (cls || ""), nf(n) + " " + (Number(n) === 1 ? one : many))); }
            chip(s.ai_citations, "page cited in AI answers", "pages cited in AI answers", "ai"); chip(s.search_hits, "page ranks for a product name", "pages rank for product names"); chip(s.links, "page links to your products", "pages link to your products");
            if (s.by_hand) sig.appendChild(el("span", "sig", "Added by hand"));
            top.appendChild(name); top.appendChild(sig);
            function act(label, to, cls) { var b = el("button", cls, label); b.type = "button"; b.addEventListener("click", function () { card.classList.add("busy"); rpc("set_external_source", { p_source: s.id, p_status: to }).then(function (x) { card.classList.remove("busy"); if (!x.ok) { msg.textContent = fail(x, "That was not allowed"); msg.className = "note bad"; return; } card.remove(); status(); counts(); }); }); acts.appendChild(b); }
            if (canDecide) { if (cur !== "tracked") act("Follow", "tracked", "btn small"); if (cur !== "ignored") act(cur === "tracked" ? "Stop following" : "Ignore", cur === "tracked" ? "found" : "ignored", "linkish"); if (cur === "ignored") act("Move back to review", "found", "linkish"); }
            top.appendChild(acts); card.appendChild(top);
            if ((s.products || []).length) card.appendChild(el("p", "extprod", "About: " + s.products.join(", ")));
            var pages = s.sample || []; if (pages.length) {
              var d = document.createElement("details"), sm = el("summary", null, Number(s.pages) === 1 ? "The page we found" : "Pages we found (" + nf(s.pages) + ")"), ul = el("ul", "extpages"); d.appendChild(sm);
              pages.forEach(function (p) { var li = el("li"), a = el("a", null, p.title || p.url); if (/^https?:\/\//i.test(p.url)) { a.href = p.url; a.target = "_blank"; a.rel = "noopener noreferrer nofollow"; } li.appendChild(a);
                var how = (p.found_by || []).map(function (h) { return ({ ai: "cited in an AI answer", search: "ranks in search", link: "links to you", hand: "added by hand" })[h] || h; }).join(", "); li.appendChild(el("small", null, (p.product ? p.product + " · " : "") + how)); ul.appendChild(li); });
              if (Number(s.pages) > pages.length) ul.appendChild(el("li", "more", "and " + nf(s.pages - pages.length) + " more"));
              d.appendChild(ul); card.appendChild(d); }
            list.appendChild(card);
          });
        }).catch(function () {});
      }
      var canDecide = !!agency || !!(m && m.is_admin);
      if (canDecide) { pane.appendChild(add); add.addEventListener("submit", function (e) { e.preventDefault(); var v = inp.value.trim(); if (!v) return; ab.disabled = true; rpc("add_external_source", { p_tenant: c.id, p_where: v }).then(function (r) { ab.disabled = false; if (!r.ok) { an.textContent = fail(r, "That could not be added"); an.className = "note bad"; return; } inp.value = ""; an.textContent = "Added."; an.className = "note"; status(); if (cur === "tracked") load(); else show("tracked"); }); }); }
      show(cur, true); status();
    }

    // ---- Settings: how much proof this company asks for.
    var PRESETS = [["light", "Light", "What your website and documents say is taken as stated. Suits a small firm or a consultancy."],
                   ["standard", "Standard", "Website statements and manufacturer specifications are taken as stated. Advice and policy need one person to confirm."],
                   ["strict", "Strict", "Nothing is taken as stated. Every fact needs two people at the company, and the agency cannot confirm."],
                   ["advanced", "Advanced", "Set each rule yourself."]];
    var RULES = [["accept_statements", "Accept company statements as the website and documents give them"],
                 ["accept_specifications", "Accept specifications from manufacturer documents"],
                 ["accept_other", "Accept everything else as stated, including advice and policy"],
                 ["agency_may_confirm", "Allow the agency to confirm and update facts, on a named person's word"]];
    function billingPage() {
      var rpcB = function (fn, args) { return authed(function (tk) { return call("/rest/v1/rpc/" + fn, { method: "POST", body: args }, tk); }); };
      var day = function (t) { return t ? new Date(t).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" }) : ""; };
      var p = el("div", "panel"); pane.appendChild(p); p.appendChild(el("p", "empty", "Loading\u2026"));
      rpcB("my_billing", { p_tenant: c.id }).then(function (r) {
        if (!p.isConnected) return; p.textContent = "";
        if (!r.ok || !r.data) { p.appendChild(el("p", "empty", fail(r, "Billing could not be loaded."))); return; }
        var d = r.data, lim = d.limits || {}, use = d.use || {};
        p.appendChild(el("h2", null, "Your plan"));
        if (d.billed_to === "nobody") {
          p.appendChild(el("p", null, c.name + " is not billed. Nothing is owed, and nothing here stops for a payment reason."));
        } else if (!d.payer) {
          p.appendChild(el("p", null, d.billed_to === "agency" ? c.name + " is billed through your agency. Ask them about the plan and what it holds." : c.name + " pays for itself. Its billing is shown to its own admins."));
          if (d.runs === false) p.appendChild(el("p", "note", "Scheduled work is paused for a payment reason. Everything already here can still be read."));
          return;
        } else {
          var says = { active: "Active." + (d.period_end ? " The next payment is on " + day(d.period_end) + "." : ""),
            ending: "Active until " + day(d.ends_on) + ". It will not renew after that.",
            retrying: "A payment failed and is being tried again. Everything keeps running until " + day(d.grace_until) + ". Updating the card puts it right.",
            overdue: "Payment is overdue, so scheduled work is paused. You can still sign in and read everything. Nothing has been deleted, and work starts again once payment is made.",
            ended: "The subscription has ended, so scheduled work has stopped. You can still sign in and read everything. Nothing has been deleted.",
            not_started: "Not started. Set-up begins when the first payment is completed." }[d.state] || "";
          var st = el("p", d.runs ? null : "note", says); p.appendChild(st);
          if (d.state === "not_started") {
            if (route().sub === "waiting") {
              st.textContent = "Waiting for confirmation from Stripe. This usually takes a few seconds, and this page updates by itself. Nothing starts until Stripe confirms the payment.";
              var tries = (billingPage.tries = (billingPage.tries || 0) + 1);
              if (tries < 40) setTimeout(function () { if (p.isConnected && route().page === "billing" && route().sub === "waiting") { pane.textContent = ""; billingPage(); } }, 4000);
              else st.textContent = "Stripe has not confirmed a payment yet. If you paid, this page will show it once the confirmation arrives; you do not need to pay again. If you left the checkout before paying, start again below.";
              if (tries < 40) return;
            }
            p.appendChild(el("p", null, "VeroContext is $197 a month for one company in one market" + (d.setup_fee ? ", with a one-off set-up charge of $297" : "") + ". Payment is taken on Stripe's own page. You can cancel at any time and keep what you have paid for until the end of the month."));
            var start = el("button", "btn", d.checkout_sent ? "Open the checkout again" : "Start the subscription"), sm = el("p", "note"); start.type = "button"; start.id = "vc-billing-start";
            start.addEventListener("click", function () {
              start.disabled = true; sm.textContent = "";
              authed(function (t) { return call("/api/billing/checkout", { method: "POST", body: { tenant_id: c.id }, own: true }, t); }).then(function (x) {
                if (x.ok && x.data && x.data.go) { location.href = x.data.go; return; }
                start.disabled = false; sm.textContent = (x.data && x.data.message) || "The checkout could not be started. Nothing was charged."; });
            });
            p.appendChild(start); p.appendChild(sm);
          } else if (route().sub === "waiting") { billingPage.tries = 0; setRoute("billing", "", true); }
          if (d.state !== "not_started") {
            var mg = el("button", "btn", "Payment details, invoices and cancelling"), mm = el("p", "note"); mg.type = "button"; mg.id = "vc-billing-portal";
            mg.addEventListener("click", function () {
              mg.disabled = true; mm.textContent = "";
              authed(function (t) { return call("/api/billing/portal", { method: "POST", body: { tenant_id: c.id }, own: true }, t); }).then(function (x) {
                if (x.ok && x.data && x.data.go) { location.href = x.data.go; return; }
                mg.disabled = false; mm.textContent = (x.data && x.data.message) || "Stripe's page could not be opened."; });
            });
            p.appendChild(mg); p.appendChild(mm); p.appendChild(el("p", "hint", "This opens Stripe's own page, where you can change the card, download invoices, or cancel. Cancelling takes effect at the end of the month you have paid for."));
          }
          var it = d.items || {}, extra = [];
          if (it.vc_market) extra.push(it.vc_market + " extra market" + (it.vc_market > 1 ? "s" : ""));
          var deep = (Number(it.vc_deep_line) || 0) + 3 * (Number(it.vc_deep_line_3) || 0);
          if (deep) extra.push("deep answer tracking for " + deep + " product line" + (deep > 1 ? "s" : ""));
          if (d.state !== "not_started") p.appendChild(el("p", "hint", "VeroContext, monthly" + (extra.length ? ", with " + extra.join(" and ") : "") + "."));
        }
        var h = el("h2", null, "What you use"); p.appendChild(h);
        var tb = el("table", "spec"), hr = el("tr"); ["", "You have", "Your plan holds"].forEach(function (x) { hr.appendChild(el("th", null, x)); }); tb.appendChild(hr);
        [["Markets", "markets"], ["Product lines", "lines"], ["Approved product pages", "product_pages"], ["Questions tracked each week", "questions_week"], ["Product lines followed in depth", "deep_lines"]].forEach(function (x) {
          var tr = el("tr"), cap = lim[x[1]], n = Number(use[x[1]]) || 0;
          tr.appendChild(el("td", null, x[0])); tr.appendChild(el("td", null, String(n)));
          var td = el("td", null, cap === null || cap === undefined ? "No limit" : String(cap)); if (cap !== null && cap !== undefined && n > cap) td.className = "bad"; tr.appendChild(td); tb.appendChild(tr); });
        p.appendChild(tb);
        if (d.payer) rpcB("billing_changes", { p_tenant: c.id }).then(function (rc) {
          var rows = rc.ok && rc.data || []; if (!rows.length || !p.isConnected) return;
          var cash = function (v, cur) { return v === null || v === undefined ? "" : (String(cur).toLowerCase() === "usd" ? "$" : String(cur || "").toUpperCase() + " ") + (Number(v) / 100).toFixed(2); };
          var box2 = el("div"); box2.id = "vc-billing-changes"; box2.appendChild(el("h2", null, "Additions to your plan"));
          var t2 = el("table", "spec"), h2 = el("tr"); ["When", "What", "A month", "Charged then", "Confirmed by", ""].forEach(function (x) { h2.appendChild(el("th", null, x)); }); t2.appendChild(h2);
          rows.forEach(function (x) { var tr = el("tr"); [new Date(x.at).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }), "Followed in depth" + (x["for"] ? ": " + x["for"] : ""), cash(x.monthly, x.currency), x.paid ? cash(x.due, x.currency) : "", x.by || "", x.paid ? "Paid" : "Payment did not go through. Nothing was added."].forEach(function (v) { tr.appendChild(el("td", null, v)); }); t2.appendChild(tr); });
          box2.appendChild(t2); p.appendChild(box2); });
        var pick = el("a", "btn small", "Choose or add product lines followed in depth"); pick.id = "vc-billing-lines"; pick.href = "#/prompt-tracking/lines"; p.appendChild(pick);
        p.appendChild(el("p", "hint", "A limit is met when something new is made: a product line at Set-up, a product page when it is approved, a question when it is added. Nothing you already hold is ever removed because of a limit."));
      });
    }
    function settings() {
      var p = el("div", "panel"), msg = el("p", "note"), adv = el("div", "adv"), boxes = {}, two = document.createElement("input"), chosen = c.verify_preset;
      p.appendChild(el("h2", null, "How facts are verified")); p.appendChild(el("p", null, "Choose how much proof " + c.name + " asks for before a fact counts as verified."));
      var cards = el("div", "presets");
      PRESETS.forEach(function (x) {
        var l = el("label", "preset"), i = document.createElement("input"); i.type = "radio"; i.name = "preset" + c.id; i.value = x[0]; i.checked = x[0] === chosen;
        l.appendChild(i); var t = el("span"); t.appendChild(el("b", null, x[1])); t.appendChild(el("small", null, x[2])); l.appendChild(t); cards.appendChild(l);
        i.addEventListener("change", function () { chosen = x[0]; adv.hidden = chosen !== "advanced"; });
      });
      p.appendChild(cards);
      RULES.forEach(function (r) { var l = el("label"), i = document.createElement("input"); i.type = "checkbox"; i.checked = !!c[r[0]]; l.appendChild(i); l.appendChild(document.createTextNode(r[1])); adv.appendChild(l); boxes[r[0]] = i; });
      var l2 = el("label"); two.type = "checkbox"; two.checked = c.confirmations_needed === 2; l2.appendChild(two); l2.appendChild(document.createTextNode("Ask for two people to confirm each fact")); adv.appendChild(l2);
      adv.hidden = chosen !== "advanced"; p.appendChild(adv);
      p.appendChild(el("p", "hint", "In every setting: a contradiction between two of your own documents always needs a person, and a claim about the outside world always needs a citation."));
      var save = el("button", "btn", "Save and apply"); save.type = "button"; p.appendChild(save); p.appendChild(msg); pane.appendChild(p);
      save.addEventListener("click", function () {
        var body = { verify_preset: chosen };
        if (chosen === "advanced") { RULES.forEach(function (r) { body[r[0]] = boxes[r[0]].checked; }); body.confirmations_needed = two.checked ? 2 : 1; }
        save.disabled = true; msg.className = "note"; msg.textContent = "Applying…";
        authed(function (tk) {
          return call("/rest/v1/tenant?id=eq." + c.id, { method: "PATCH", body: body, prefer: "return=representation" }, tk).then(function (x) {
            if (!x.ok || !x.data || !x.data.length) throw x;
            Object.assign(c, x.data[0]);
            return call("/rest/v1/rpc/apply_policy", { method: "POST", body: { p_tenant: c.id } }, tk);
          });
        }).then(function (x) {
          save.disabled = false; if (!x.ok) throw x;
          RULES.forEach(function (r) { boxes[r[0]].checked = !!c[r[0]]; }); two.checked = c.confirmations_needed === 2;
          msg.textContent = "Saved. " + Number(x.data.accepted).toLocaleString("en-GB") + " facts newly accepted from their source, " + Number(x.data.returned_to_unverified).toLocaleString("en-GB") + " returned to unverified."; counts();
        }).catch(function (x) { save.disabled = false; msg.textContent = fail(x, "Those settings could not be saved"); msg.className = "note bad"; });
      });
    }
    counts(); routeGo(); if (!route().page) setRoute(slugOf(tabs[0]), "", true);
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
