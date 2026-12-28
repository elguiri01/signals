#!/usr/bin/env python3
"""Does the planner's logic hold for a trade it was not made on? Two invented companies, unlike the first client and
unlike each other: a maker of hand dryers (products) and an engineering consultancy (services). Nothing is saved:
the grouping and the page proposals are printed for a person to read. Costs a few cents.
    python3 tools/test_any_trade.py"""
import sys
sys.path.insert(0, "/home/adrian/signals/tools"); sys.path.insert(0, "/home/adrian/orchestrator")
import planner as P, answers as A
import orchestrator as orc

SPENT = [0.0]


def ask(body, system, mx, what):
    txt, cost = orc.call_claude(body, model=A.MODEL, system=system, max_tokens=mx); SPENT[0] += float(cost or 0)
    return txt


CASES = [
 ("Northflow Dryers (invented)", "a UK maker of electric hand dryers for commercial washrooms, sold to facilities managers, schools, pubs and washroom fitters",
  ["Hand dryers for schools", "Quiet hand dryers", "HEPA filters and spares"],
  [("Northflow Blade 2", ["Blade 2 dries hands in 10 seconds.", "Blade 2 is rated at 1,000 W.", "Blade 2 has a HEPA filter as standard."]),
   ("Northflow Blade Junior", ["Blade Junior mounts at 800 mm for primary schools.", "Blade Junior runs at 72 dB."]),
   ("Northflow Whisper", ["Whisper runs at 68 dB at 1 m.", "Whisper is intended for libraries, clinics and offices."]),
   ("Northflow Whisper Plus", ["Whisper Plus runs at 70 dB with a heated airflow.", "Whisper Plus is intended for care homes and surgeries."]),
   ("Northflow Tank 5", ["Tank 5 has a stainless steel vandal-resistant cover.", "Tank 5 is intended for stadiums, pubs and service stations."]),
   ("Northflow Tank 5 ECO", ["Tank 5 ECO uses 550 W with no heating element.", "Tank 5 ECO has a steel cover fixed with security screws."]),
   ("Northflow HEPA cartridge H13", ["The H13 cartridge fits Blade 2, Whisper and Whisper Plus.", "Replace the H13 cartridge every 12 months."]),
   ("Northflow recess kit", ["The recess kit sets a Whisper 60 mm into the wall to meet accessibility projection limits."])],
  [("hand dryer too loud for classrooms next to the toilets", 14), ("paper towel costs and blocked toilets from towels", 11), ("are hand dryers hygienic compared with paper towels", 22),
   ("which hand dryer height for small children and wheelchair users", 6), ("dryers vandalised in pub toilets", 5), ("how much electricity a hand dryer uses a year", 9)],
  ["Dyson", "Mitsubishi Electric", "Airdri", "Velair"]),
 ("Harrow & Pike Engineers (invented)", "a structural and civil engineering consultancy in the north of England, working for homeowners, architects, housing associations and small developers",
  ["Structural surveys", "Calculations for building control", "Temporary works"],
  [("Pre-purchase structural survey", ["A pre-purchase structural survey is carried out by a chartered structural engineer.", "The report is issued within 5 working days of the visit."]),
   ("Specific defect report", ["A specific defect report covers one named defect such as a crack, a bowing wall or a sagging roof.", "It is for homeowners and for insurers."]),
   ("Subsidence monitoring", ["Crack monitoring runs for 12 months with readings every 8 weeks.", "Monitoring is for insurers and loss adjusters."]),
   ("Beam calculations for wall removal", ["Steel beam calculations are provided for building control approval.", "Calculations for a single opening are returned in 7 working days."]),
   ("Loft conversion structural design", ["The loft conversion package includes floor, roof and steel beam design with drawings.", "It is for homeowners, architects and loft companies."]),
   ("Extension structural design", ["Foundation, beam and lintel design for single and two storey extensions."]),
   ("Temporary works design", ["Temporary works design covers propping, needling and facade retention.", "It is for contractors under BS 5975."]),
   ("Party wall structural advice", ["Structural advice to party wall surveyors on excavation near a neighbour's foundations."])],
  [("crack in wall is it subsidence or settlement", 31), ("do i need a structural engineer or a surveyor", 27), ("how much do beam calculations cost", 18),
   ("building control wants structural calculations for knocking down a wall", 16), ("mortgage lender asked for a structural engineers report", 12), ("builder says no calcs needed for a steel beam", 8)],
  ["Arup", "local chartered engineers", "RICS surveyors"]),
]

ok = True
for co, does, own, items, heard, makers in CASES:
    ks, ps = P.group_items(ask, co, does, own, [], [], items)
    print("\n==", co, "\n   clusters:", [(k["name"], k["head_terms"]) for k in ks])
    by = {}
    for i, k, t in ps:
        by.setdefault(k, {}).setdefault(t, []).append(items[i][0])
    for k in ks:
        types = {t: v for t, v in by.get(k["slug"], {}).items() if t}
        print("   %s -> types %s" % (k["name"], types))
        head = (k["head_terms"] or [k["name"]])[0]
        have = [("pillar", k["name"], head), ("howto", "How to choose a " + head, "how to choose a " + head), ("tool", "Which %s do I need?" % head, "which " + head)]
        more, hf, _t = P.asked_pages(ask, co, k["name"], head, types, [n for n in by.get(k["slug"], {}).get("", [])], heard, makers, [], have, dict(P.CAPS))
        for p in more:
            print("      %-10s %-70s | %s" % (p["kind"], p["title"][:70], p["owns"]))
        text = " ".join([k["name"]] + k["head_terms"] + list(types) + [p["title"] + " " + p["owns"] + " " + p["why"] for p in more]).lower()
        leak = [w for w in ("hoist", "sling", "carer", "patient", "nursing", "profiling", "mattress", "care home") if w in text and w not in (does + " ".join(f for _n, fs in items for f in fs)).lower()]
        if leak:
            ok = False; print("      LEAK from the first client's trade:", leak)
    if not ks or len(ps) < len(items) * 0.8:
        ok = False; print("   NOT GROUPED")
print("\nTEST SUMMARY: %s; spent $%.2f" % ("no words from the first client's trade leaked, and both companies were grouped" if ok else "FAILED", SPENT[0]))
