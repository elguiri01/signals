#!/usr/bin/env python3
"""Wire cross-customer learning into what already runs (30 December 2026).
  jobs.py     loads learn.py's handlers; queues system.learning once a day.
  answers.py  the scorer returns a confidence; each verdict is also written as a judgment (learn_tag) with the model
              and the prompt version. The scoring prompt gains one field and becomes score-2; the rules it scores by
              are unchanged.
Idempotent, anchor-checked, backs up both targets, writes nothing on any mismatch."""
import pathlib, shutil, sys
T = pathlib.Path(__file__).resolve().parents[1]
j, a = T / "jobs.py", T / "answers.py"
js, as_ = j.read_text(), a.read_text()
if "system.learning" in js and "SCORE_VERSION" in as_:
    sys.exit("already applied")
J = [("answers, planner, replies ", "answers, planner, replies, learn "),
     ("    if not c.execute(\"select 1 from job where kind='system.watch'",
      "    if not c.execute(\"select 1 from job where kind='system.learning' and (state in ('queued','running') or created_at > now() - interval '24 hours')\").fetchone():\n"
      "        enqueue(c, None, \"system.learning\", max_attempts=1); n += 1              # the anonymised totals, once a day\n"
      "    if not c.execute(\"select 1 from job where kind='system.watch'")]
A = [('Reply with a JSON array and nothing else, one object for every item: {"i": number, "verdict": "...", "note": "..."}."""\n',
      'confidence: a number from 0 to 1, how sure you are of the verdict.\n\n'
      'Reply with a JSON array and nothing else, one object for every item: {"i": number, "verdict": "...", "note": "...", "confidence": number}."""\n'
      'SCORE_VERSION = "score-2"          # score-1 asked for no confidence; the rules a verdict is given by are the same\n'),
     ('                    verdicts[part[o["i"]][0]] = (o["verdict"], str(o.get("note") or "")[:200])\n',
      '                    try:\n'
      '                        cf = max(0.0, min(1.0, round(float(o.get("confidence")), 2)))\n'
      '                    except (TypeError, ValueError):\n'
      '                        cf = None\n'
      '                    verdicts[part[o["i"]][0]] = (o["verdict"], str(o.get("note") or "")[:200], cf)\n'),
     ('        c.execute("""insert into answer_run (tenant_id, question_id, engine, model, locale, answer, sources, verdict, verdict_note, named, cited, cost_usd, brands)\n',
      '        rid = c.execute("""insert into answer_run (tenant_id, question_id, engine, model, locale, answer, sources, verdict, verdict_note, named, cited, cost_usd, brands)\n'),
     ('                     values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,%s)""", (tid, q[0], eng, model, iso, text[:20000], json.dumps(urls), v[0], v[1], named, cited, json.dumps(brands.get(i, []))))\n',
      '                     values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0,%s) returning id""", (tid, q[0], eng, model, iso, text[:20000], json.dumps(urls), v[0], v[1], named, cited, json.dumps(brands.get(i, [])))).fetchone()[0]\n'
      '        if v[0]:                                                            # the verdict as a judgment too: who gave it, with which prompt, how sure\n'
      '            mine = v[0] != "no_answer"\n'
      '            c.execute("select learn_tag_add(%s,\'answer_run\',%s,\'verdict\',%s,%s,%s,%s,%s::numeric)", (tid, str(rid), v[0], "model" if mine else "rule", MODEL if mine else "", SCORE_VERSION if mine else "", v[2] if len(v) > 2 else None))\n')]
for src, pairs in ((js, J), (as_, A)):
    for old, new in pairs:
        if src.count(old) != 1:
            sys.exit("anchor mismatch, nothing written: " + old[:70])
for old, new in J:
    js = js.replace(old, new)
for old, new in A:
    as_ = as_.replace(old, new)
shutil.copy(j, str(j) + ".bak-20261230-learning"); shutil.copy(a, str(a) + ".bak-20261230-learning")
j.write_text(js); a.write_text(as_); print("patched jobs.py and answers.py")
