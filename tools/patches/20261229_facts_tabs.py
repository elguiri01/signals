#!/usr/bin/env python3
"""The facts tabs showed nothing: since facts gained a second link to the entity table (for versions), the request
that joins a fact to its product was ambiguous and was refused, and the page showed a refusal as an empty list.
The join now names its link, a refusal is shown as one, and the filter lists only what has facts. Idempotent."""
import pathlib, sys
p = pathlib.Path(__file__).resolve().parents[2] / "app" / "app.js"
s = p.read_text()
if "fact_subjects" in s:
    sys.exit("already applied")


def rep(a, b, what):
    global s
    if s.count(a) != 1:
        sys.exit("anchor %r found %d times: nothing written" % (what, s.count(a)))
    s = s.replace(a, b)


rep("check_result,check_note,entity(name),fact_source(quote,document(title))&", "check_result,check_note,entity!fact_tenant_id_entity_id_fkey(name),fact_source(quote,document(title))&", "join")
rep('''          var rows = r.data || []; total = Number(r.range.split("/")[1]) || 0;
          if (reset && !rows.length) list.appendChild(''', '''          if (!r.ok) { more.disabled = false; more.hidden = true; if (reset) list.appendChild(el("p", "ckflag bad", fail(r, "These facts could not be loaded. Tell us through Help."))); return; }
          var rows = r.data || []; total = Number(r.range.split("/")[1]) || 0;
          if (reset && !rows.length) list.appendChild(''', "refusal")
rep('''prod.setAttribute("aria-label", "Product"); opt(prod, "All products", "");''', '''prod.setAttribute("aria-label", "What the fact is about"); opt(prod, "Everything", "");''', "label")
rep('''return Promise.all([call("/rest/v1/entity?select=id,name&" + T + "&status=in.(active,proposed)&order=name", null, tk), call("/rest/v1/member?select=user_id,display_name,email&" + T, null, tk)]); }).then(function (r) {
        (r[0].data || []).forEach(function (e) { opt(prod, e.name, e.id); });''', '''return Promise.all([call("/rest/v1/rpc/fact_subjects", { method: "POST", body: { t: c.id, p_verified: !!verified } }, tk), call("/rest/v1/member?select=user_id,display_name,email&" + T, null, tk)]); }).then(function (r) {
        (r[0].data || []).forEach(function (e) { opt(prod, e.name + " (" + e.n + ")", e.id); });''', "subjects")
p.write_text(s)
print("applied")
