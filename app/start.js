// The sign-up page. Everything here is a convenience: the server checks every rule again and decides.
(function () {
  var API = location.hostname === "verocontext.com" ? "https://app.verocontext.com" : "";
  var $ = function (id) { return document.getElementById(id); }, q = new URLSearchParams(location.search), st = null, choice = null;
  var msg = function (t, bad) { var m = $("msg"); m.textContent = t || ""; m.className = "msg" + (bad ? " bad" : ""); };
  var host = function (v) { return String(v || "").trim().toLowerCase().replace(/^[a-z]+:\/\//, "").replace(/[\/?#:].*$/, "").replace(/^www\./, ""); };
  var same = function (email, h) { var d = String(email).trim().toLowerCase().split("@")[1] || ""; return !!d && !!h && (d === h || d.endsWith("." + h) || h.endsWith("." + d)); };
  function pick(c) {
    if (c && st && !q.has("test") && !(c === "free" ? st.free_open : st.paid_open)) return;
    choice = c;
    ["free", "paid"].forEach(function (k) { $("way-" + k).classList.toggle("on", k === c); $("way-" + k).querySelector("input").checked = k === c; });
    $("go-text").textContent = c === "free" ? "Send me a sign-in link" : c === "paid" ? "Continue to payment" : "Choose a plan above";
    $("go").className = "cta" + (c === "paid" ? " gold" : "");
    $("under").textContent = c === "free" ? "Free one-off check. No credit card required." : c === "paid" ? "You pay on Stripe's own page. We never see your card." : "";
    $("site-hint").textContent = c === "paid" ? "Your company's public website." : "The public website you want us to check.";
    $("email-hint").textContent = c === "paid" ? "We'll send your sign-in link here once Stripe confirms the payment. No password needed." : "Use an email at your website's own domain. We'll send your sign-in link here. No password needed.";
  }
  fetch(API + "/api/signup/state").then(function (r) { return r.json(); }).then(function (d) {
    st = d || {};
    var test = q.has("test"), any = st.free_open || st.paid_open || test;
    $("closed").hidden = any; $("open").hidden = !any;
    if (!any) return;
    document.querySelectorAll("[data-n]").forEach(function (e) { if (st[e.getAttribute("data-n")] != null) e.textContent = st[e.getAttribute("data-n")]; });
    [["free", st.free_open], ["paid", st.paid_open]].forEach(function (x) { if (!x[1] && !test) { $(x[0] + "-shut").hidden = false; $("way-" + x[0]).classList.add("shut"); $("way-" + x[0]).querySelector("input").disabled = true; } });
    if (st.wording) {
      var a = $("accept-text"); a.textContent = "";
      if (st.terms_url && st.privacy_url) { a.appendChild(document.createTextNode("I accept the ")); var t = document.createElement("a"); t.href = st.terms_url; t.target = "_blank"; t.rel = "noopener"; t.textContent = "terms"; a.appendChild(t); a.appendChild(document.createTextNode(" and the ")); var p = document.createElement("a"); p.href = st.privacy_url; p.target = "_blank"; p.rel = "noopener"; p.textContent = "privacy policy"; a.appendChild(p); a.appendChild(document.createTextNode(".")); }
      else a.textContent = st.wording.accept;
      if (st.wording.news) $("news-text").textContent = st.wording.news;
      if (st.wording.read) { $("read-line").textContent = st.wording.read; $("read-line").hidden = false; }
    }
    if (st.turnstile) {                                                    // Cloudflare's check. The server decides; this only collects the result
      var sc = document.createElement("script"); sc.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"; sc.async = true;
      sc.onload = function () { tsId = window.turnstile.render("#human", { sitekey: st.turnstile, action: "signup" }); };     // rendered once the script has loaded; turnstile.ready() refuses a script added this way
      document.head.appendChild(sc);
    }
    if (q.has("paid")) { $("f").hidden = true; var d2 = document.createElement("div"); d2.className = "shut-note"; d2.textContent = "Thank you. When Stripe confirms the payment we will email you a sign-in link. That usually takes under a minute."; $("formcard").appendChild(d2); $("signup").scrollIntoView(); return; }
    if (q.has("left")) msg("You left before paying. Nothing was charged and no account was made.");
    pick(q.get("way") === "paid" ? "paid" : q.get("way") === "free" ? "free" : null);
  }).catch(function () { $("closed").hidden = false; });
  ["free", "paid"].forEach(function (k) { $("way-" + k).addEventListener("change", function () { pick(k); msg(""); }); });
  document.querySelectorAll("[data-pick]").forEach(function (a) { a.addEventListener("click", function () { pick(a.getAttribute("data-pick")); msg(""); setTimeout(function () { $("name").focus({ preventScroll: true }); }, 0); }); });
  $("website").addEventListener("blur", function () {                      // does the website answer? The browser's look is only a hint; the server looks again
    var h = host(this.value), note = $("site-note"); note.textContent = "";
    if (!/^([a-z0-9-]+\.)+[a-z]{2,}$/.test(h)) return;
    fetch("https://" + h + "/", { mode: "no-cors", cache: "no-store" }).then(function () { note.textContent = ""; }).catch(function () { note.textContent = "We could not reach " + h + " from your browser. Please check the address."; });
  });
  var tsId = null;
  // The first look at the website, in the browser that pressed the button. A few public findings and nothing else.
  function el(tag, cls, text) { var x = document.createElement(tag); if (cls) x.className = cls; if (text != null) x.textContent = text; return x; }
  function source(o) { var p = el("p", "q-src"), ok = /^https?:\/\//.test(o.page_url || ""), a = el(ok ? "a" : "span", null, o.page_title || o.page_url || "a page of your website"); if (ok) { a.href = o.page_url; a.target = "_blank"; a.rel = "noopener noreferrer"; } p.appendChild(document.createTextNode("From ")); p.appendChild(a); return p; }
  function showQuick(box, d) {
    box.textContent = "";
    box.appendChild(el("h2", null, "A first look at " + (d.website || "your website")));
    if (d.state === "queued" || d.state === "working") { if (!(d.facts || []).length) { box.appendChild(el("p", "q-wait", "Reading the first pages of your website\u2026")); return false; } }
    if (d.could_not || !(d.facts || []).length) { box.appendChild(el("p", null, "Nothing worth showing was found in the first pages. Your full check starts when you open the sign-in link, and reads up to " + d.full_pages + " pages.")); return true; }
    if (d.contradiction) {
      var k = el("div", "q-clash"); k.appendChild(el("h3", null, "Two of your pages disagree"));
      ["a", "b"].forEach(function (s) { k.appendChild(el("blockquote", null, d.contradiction[s].text)); k.appendChild(source(d.contradiction[s])); });
      box.appendChild(k);
    }
    box.appendChild(el("h3", null, "What your website states"));
    d.facts.forEach(function (f) { var w = el("div", "q-fact"); if (f.about) w.appendChild(el("p", "q-about", f.about)); w.appendChild(el("blockquote", null, f.text)); var s = source(f); s.appendChild(document.createTextNode(" \u00b7 " + f.state)); w.appendChild(s); box.appendChild(w); });
    if (d.state === "done" && d.none_yet) box.appendChild(el("p", "q-none", "No contradiction in the first " + d.pages_read + " pages read. The full check reads up to " + d.full_pages + " pages. It also looks at other websites that describe what you sell, and at forum conversations in your field."));
    box.appendChild(el("p", "q-foot", "This is a first look, not your results. Nobody at your company has confirmed these. The full check starts when you open the sign-in link."));
    return d.state === "done" || d.state === "failed";
  }
  function watchQuick(box, q) {
    var tries = 0;
    (function ask() {
      fetch(API + "/api/signup/quick", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(q) }).then(function (r) { return r.json(); }).then(function (d) {
        if (!d || !d.state) { box.hidden = true; return; }
        box.hidden = false;
        if (!showQuick(box, d) && ++tries < 120) setTimeout(ask, 1500);
      }).catch(function () { if (++tries < 120) setTimeout(ask, 3000); });
    })();
  }
  $("f").addEventListener("submit", function (e) {
    e.preventDefault(); msg("");
    var v = { name: $("name").value.trim(), company: $("company").value.trim(), website: $("website").value.trim(), email: $("email").value.trim() }, h = host(v.website);
    if (!choice) return msg("Choose a plan first: the free check or the full product.", true);
    if (v.name.length < 2) return msg("Please give your name.", true);
    if (v.company.length < 2) return msg("Please give your company's name.", true);
    if (!/^([a-z0-9-]+\.)+[a-z]{2,}$/.test(h)) return msg("That does not look like a website address. For example: yourcompany.com", true);
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v.email)) return msg("That does not look like an email address.", true);
    if (choice === "free" && !same(v.email, h)) return msg("For a free check your email address must be at " + h + ", so that nobody runs a check on someone else's website. The full product has no such rule.", true);
    if (!$("accept").checked) return msg("Please tick the box to accept the terms and the privacy policy.", true);
    var human = tsId != null && window.turnstile ? window.turnstile.getResponse(tsId) : "";
    if (st.turnstile && !human) return msg("Please complete the check above the button, then press it again.", true);
    var b = $("go"); b.disabled = true; msg(choice === "paid" ? "Checking, then taking you to Stripe\u2026" : "Checking your website\u2026");
    fetch(API + "/api/signup", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ choice: choice, name: v.name, company: v.company, website: v.website, email: v.email, accept: true, news: $("news").checked, wording: (st.wording || {}).version, fax: $("fax").value, human: human }) })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok && d.ok, d: d }; }); })
      .then(function (r) {
        if (!r.ok) { b.disabled = false; if (tsId != null && window.turnstile) window.turnstile.reset(tsId); return msg(r.d.message || "That did not go through. Please try again.", true); }
        if (r.d.go) { location.assign(API + r.d.go); return; }
        $("f").hidden = true;
        var d = document.createElement("div"); d.className = "shut-note"; d.textContent = "Check your email. We have sent a sign-in link to " + v.email + ". Open it to start your free check." + (r.d.later ? " Your results will follow by email." : ""); $("formcard").appendChild(d);
        if (r.d.quick) { var box = el("div", "quick"); box.id = "quick"; box.setAttribute("aria-live", "polite"); box.hidden = true; $("formcard").appendChild(box); watchQuick(box, r.d.quick); }
      }).catch(function () { b.disabled = false; msg("That did not go through. Please try again.", true); });
  });
})();
