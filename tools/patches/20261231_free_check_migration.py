#!/usr/bin/env python3
"""Writes supabase/migrations/20270106110000_free_check.sql. Run once; the migration it writes is what is deployed.

The one part that cannot be typed by hand safely is accept_setup: its body (how a proposal becomes settings) has to
serve two callers, a person accepting and a free check using a proposal nobody has reviewed. So the body is taken
from the live function, the two auth checks are lifted into a thin accept_setup, and the rest becomes use_setup.
Every anchor is checked; on any mismatch nothing is written."""
import pathlib, re, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import db

OUT = HERE.parent.parent / "supabase" / "migrations" / "20270106110000_free_check.sql"
c = db.connect()
src = c.execute("select pg_get_functiondef(oid) from pg_proc where proname='accept_setup' and pronamespace='public'::regnamespace").fetchone()[0]
if "use_setup(" in src:
    sys.exit("accept_setup already calls use_setup: this has been run and deployed. Nothing written.")


def once(s, a, b):
    if s.count(a) != 1:
        sys.exit("anchor not found exactly once, nothing written: " + a[:90])
    return s.replace(a, b)


body = src
body = once(body, "CREATE OR REPLACE FUNCTION public.accept_setup(p_tenant uuid, p_step text, p_proposal jsonb, p_on_word_of text DEFAULT ''::text)",
            "CREATE OR REPLACE FUNCTION public.use_setup(p_tenant uuid, p_step text, p_proposal jsonb, p_state text, p_by uuid, p_word text)")
body = once(body, "declare role text := setup_role(p_tenant); w text := btrim(coalesce(p_on_word_of, '')); st setup_step;", "declare w text := btrim(coalesce(p_word, '')); st setup_step;")
body = once(body, "  if auth.uid() is null or role is null then raise exception 'only an admin at the company, or its agency, can accept set-up'; end if;\n",
            "  if p_state not in ('accepted', 'unreviewed') then raise exception 'no such state'; end if;\n")
body = once(body, "  if role = 'agency' and w = '' then raise exception 'say on whose word at the company you are accepting this'; end if;\n", "")
body = once(body, "if not found or st.state not in ('proposed', 'accepted') then", "if not found or st.state not in ('proposed', 'accepted', 'unreviewed') then")
body = once(body, "update setup_step set state = 'accepted', proposal = case when p_step = 'places' then proposal else p_proposal end, decided_by = auth.uid(), on_word_of = w, decided_at = now()",
            "update setup_step set state = p_state, proposal = case when p_step = 'places' then proposal else p_proposal end, decided_by = p_by, on_word_of = w, decided_at = now()")
body = once(body, "  if p_step = 'profile' and not exists (select 1 from setup_step where tenant_id = p_tenant and step = 'pain_points' and state in ('proposed', 'accepted', 'working')) then",
            "  if p_state <> 'accepted' then\n    null;                                  -- a free check runs its own stages in its own order\n  elsif p_step = 'profile' and not exists (select 1 from setup_step where tenant_id = p_tenant and step = 'pain_points' and state in ('proposed', 'accepted', 'working')) then")
body = body.rstrip().rstrip(";") + ";"

sql = (HERE / "20261231_free_check.sql.in").read_text().replace("--@@USE_SETUP@@", body)
OUT.write_text(sql)
print("written:", OUT, len(sql), "characters")
