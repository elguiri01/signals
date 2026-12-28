#!/usr/bin/env python3
"""The general posting guidelines were one text for every company, written with the first client's trade in it
("a carer", "a free NHS or council route", "their own therapist, nurse or doctor"). They become trade-neutral, and a
company may have its own wording in its tracker settings ("guidelines"), which wins. The first client keeps, word
for word, the text it has now. Idempotent, anchor-checked."""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import db

p = pathlib.Path(__file__).resolve().parents[1] / "forum.py"
s = p.read_text()
OLD = '''    g = c.execute("select summary from forum_rules where key='_guidelines'").fetchone()'''
NEW = '''    g = (cfg["guidelines"],) if isinstance(cfg.get("guidelines"), dict) else c.execute("select summary from forum_rules where key='_guidelines'").fetchone()   # a company's own wording wins over the general text'''
if NEW not in s:
    if s.count(OLD) != 1:
        sys.exit("anchor found %d times: nothing written" % s.count(OLD))
    p.write_text(s.replace(OLD, NEW))
c = db.connect()
g = c.execute("select summary from forum_rules where key='_guidelines'").fetchone()[0]
text = json.dumps(g)
if "NHS" not in text and "carer" not in text:
    sys.exit("the general guidelines are already trade-neutral")
tid, cfg = c.execute("select t.id, s.config from tenant t join tracker_state s on s.tenant_id=t.id where t.slug='lisclare'").fetchone()
if not isinstance(cfg.get("guidelines"), dict):
    cfg["guidelines"] = g
    c.execute("update tracker_state set config=%s where tenant_id=%s", (json.dumps(cfg), tid))
swaps = [("Never post as a customer, a carer or anyone you are not.", "Never post as a customer or as anyone you are not."),
         ("a free NHS or council route", "a free or public route"),
         ("No advice about one person's care", "No advice on one person's own case"),
         ("You can explain how equipment works and what to ask. Whether it is right for a particular person is for their own therapist, nurse or doctor. Say that, and say who to ask.",
          "You can explain how things work and what to ask. Whether something is right for one particular person or place is for the professional who knows their case. Say that, and say who to ask."),
         ("is wrong about the equipment", "is wrong about a product or service"),
         ("Many of these forums are where people come at a very hard time.", "Some forums are where people come at a hard time.")]
for a, b in swaps:
    if text.count(json.dumps(a)[1:-1]) != 1:
        c.rollback(); sys.exit("guideline wording %r found %d times: nothing changed" % (a[:40], text.count(json.dumps(a)[1:-1])))
    text = text.replace(json.dumps(a)[1:-1], json.dumps(b)[1:-1])
c.execute("update forum_rules set summary=%s where key='_guidelines'", (text,))
c.commit()
print("applied: general guidelines are trade-neutral; Lisclare keeps its own wording")
