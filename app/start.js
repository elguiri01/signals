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
    var b = $("go"); b.disabled = true; msg(choice === "paid" ? "Checking, then taking you to Stripe\u2026" : "Checking your website\u2026");
    fetch(API + "/api/signup", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ choice: choice, name: v.name, company: v.company, website: v.website, email: v.email, accept: true, news: $("news").checked, wording: (st.wording || {}).version, fax: $("fax").value }) })
      .then(function (r) { return r.json().then(function (d) { return { ok: r.ok && d.ok, d: d }; }); })
      .then(function (r) {
        if (!r.ok) { b.disabled = false; return msg(r.d.message || "That did not go through. Please try again.", true); }
        if (r.d.go) { location.assign(API + r.d.go); return; }
        $("f").hidden = true;
        var d = document.createElement("div"); d.className = "shut-note"; d.textContent = "Check your email. We have sent a sign-in link to " + v.email + ". Open it to start your free check."; $("formcard").appendChild(d);
      }).catch(function () { b.disabled = false; msg("That did not go through. Please try again.", true); });
  });
})();
