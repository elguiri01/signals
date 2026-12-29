#!/usr/bin/env python3
"""Two made-up companies in trades unlike the first client's, to prove that nothing in the product belongs to one
trade: a maker of hand dryers (products) and an engineering consultancy (services). Each is a test company under the Galena Hall agency,
marked as not real, with facts as if read from one document. No member is added, so nobody at a
client can see them. Running it again deletes and remakes them.

    python3 tools/fixture_trades.py            make both
    python3 tools/fixture_trades.py --remove   take both away
"""
import json, re, sys
sys.path.insert(0, "/home/adrian/signals/tools")
import db

F = lambda s, a="feature", v=None, u=None: (s, a, v, u)
DRYERS = {
 "slug": "vc-test-dryers", "name": "Northflow Dryers (self-test, not a real company)", "domain": "northflow.example.test",
 "describes": "a made-up UK maker of electric hand dryers for commercial washrooms, sold to facilities managers, schools, pubs and washroom fitters",
 "doc": "Northflow product guide 2026 (made up)",
 "items": {
  "Northflow Blade 2": [F("Northflow Blade 2 dries hands in 10 seconds.", "speed", 10, "s"), F("Northflow Blade 2 is rated at 1,000 W.", "power", 1000, "W"), F("Northflow Blade 2 runs at 79 dB at 1 m.", "noise_level", 79, "dB"),
                        F("Northflow Blade 2 has a HEPA filter fitted as standard."), F("Northflow Blade 2 is intended for busy washrooms such as airports, shopping centres and motorway services.", "intended_user"),
                        F("Northflow Blade 2 has a 5 year warranty.", "warranty", 5, "years"), F("Northflow Blade 2 is not recommended next to classrooms or treatment rooms because of its noise level.", "not_for"), F("Northflow Blade 2 is rated IP24.", "ip_rating")],
  "Northflow Blade Junior": [F("Northflow Blade Junior dries hands in 12 seconds.", "speed", 12, "s"), F("Northflow Blade Junior is rated at 900 W.", "power", 900, "W"), F("Northflow Blade Junior runs at 72 dB at 1 m.", "noise_level", 72, "dB"),
                             F("Northflow Blade Junior is designed to be mounted at 800 mm for primary school pupils.", "intended_user"), F("Northflow Blade Junior has a 5 year warranty.", "warranty", 5, "years"), F("Northflow Blade Junior has a HEPA filter fitted as standard.")],
  "Northflow Whisper": [F("Northflow Whisper runs at 68 dB at 1 m.", "noise_level", 68, "dB"), F("Northflow Whisper dries hands in 18 seconds.", "speed", 18, "s"), F("Northflow Whisper is rated at 700 W.", "power", 700, "W"),
                        F("Northflow Whisper is intended for libraries, clinics and offices where noise matters.", "intended_user"), F("Northflow Whisper has a 3 year warranty.", "warranty", 3, "years"), F("Northflow Whisper projects 150 mm from the wall.")],
  "Northflow Whisper Plus": [F("Northflow Whisper Plus runs at 70 dB at 1 m.", "noise_level", 70, "dB"), F("Northflow Whisper Plus dries hands in 15 seconds with heated air.", "speed", 15, "s"), F("Northflow Whisper Plus is rated at 1,150 W.", "power", 1150, "W"),
                             F("Northflow Whisper Plus is intended for care homes and doctors' surgeries.", "intended_user"), F("Northflow Whisper Plus has a 3 year warranty.", "warranty", 3, "years")],
  "Northflow Tank 5": [F("Northflow Tank 5 has a 2 mm stainless steel cover fixed with security screws."), F("Northflow Tank 5 is intended for stadiums, pubs and service stations where units are at risk of vandalism.", "intended_user"),
                       F("Northflow Tank 5 dries hands in 14 seconds.", "speed", 14, "s"), F("Northflow Tank 5 is rated at 1,600 W.", "power", 1600, "W"), F("Northflow Tank 5 runs at 82 dB at 1 m.", "noise_level", 82, "dB"), F("Northflow Tank 5 has a 7 year warranty.", "warranty", 7, "years")],
  "Northflow Tank 5 ECO": [F("Northflow Tank 5 ECO uses 550 W and has no heating element.", "power", 550, "W"), F("Northflow Tank 5 ECO has a 2 mm stainless steel cover fixed with security screws."), F("Northflow Tank 5 ECO dries hands in 16 seconds.", "speed", 16, "s"),
                           F("Northflow Tank 5 ECO runs at 80 dB at 1 m.", "noise_level", 80, "dB"), F("Northflow Tank 5 ECO has a 7 year warranty.", "warranty", 7, "years"), F("Northflow Tank 5 ECO is intended for unattended public toilets.", "intended_user")],
  "Northflow HEPA cartridge H13": [F("The Northflow H13 cartridge fits Blade 2, Blade Junior, Whisper and Whisper Plus.", "compatibility"), F("The Northflow H13 cartridge should be replaced every 12 months.", "service_interval", 12, "months"),
                                   F("The Northflow H13 cartridge is changed without tools from the underside of the dryer.", "instruction"), F("The Northflow H13 cartridge does not fit Tank 5 or Tank 5 ECO.", "not_for")],
  "Northflow recess kit": [F("The Northflow recess kit sets a Whisper or Whisper Plus 60 mm into the wall.", "compatibility"), F("With the Northflow recess kit a Whisper projects 90 mm from the wall.", "other", 90, "mm"),
                           F("The Northflow recess kit is intended for corridors and accessible toilets where a projection limit of 100 mm applies.", "intended_user"), F("The Northflow recess kit needs a wall cavity at least 70 mm deep.", "instruction")]},
 "heard": [("hand dryer too loud for classrooms next to the toilets", 14), ("paper towel costs and toilets blocked by towels", 11), ("whether hand dryers are hygienic compared with paper towels", 22),
           ("what height to fit a hand dryer for small children and wheelchair users", 6), ("hand dryers vandalised in pub toilets", 5), ("how much electricity a hand dryer uses in a year", 9)]}
ENGINEERS = {
 "slug": "vc-test-engineers", "name": "Harrow & Pike Engineers (self-test, not a real company)", "domain": "harrowpike.example.test",
 "describes": "a made-up structural and civil engineering consultancy in the north of England, working for homeowners, architects, housing associations and small developers",
 "doc": "Harrow & Pike services and fees 2026 (made up)",
 "items": {
  "Pre-purchase structural survey": [F("A Harrow & Pike pre-purchase structural survey is carried out by a chartered structural engineer.", "accreditation"), F("The pre-purchase structural survey report is issued within 5 working days of the visit.", "lead_time", 5, "days"),
                                     F("The pre-purchase structural survey is for buyers whose lender or valuer has asked for a structural engineer's report.", "intended_user"), F("The pre-purchase structural survey costs from 650 pounds for a house of up to four bedrooms.", "price", 650, "GBP"),
                                     F("The pre-purchase structural survey covers walls, floors, roof structure and visible foundations.", "deliverable"), F("The pre-purchase structural survey does not cover wiring, plumbing, damp or timber treatment.", "not_for")],
  "Specific defect report": [F("A specific defect report covers one named defect such as a crack, a bowing wall or a sagging roof.", "deliverable"), F("The specific defect report is for homeowners and for insurers.", "intended_user"),
                             F("The specific defect report costs from 420 pounds.", "price", 420, "GBP"), F("The specific defect report is issued within 5 working days of the visit.", "lead_time", 5, "days"), F("The specific defect report states the likely cause and the repair recommended.", "deliverable")],
  "Subsidence monitoring": [F("Subsidence monitoring by Harrow & Pike runs for 12 months with readings every 8 weeks.", "method", 12, "months"), F("Subsidence monitoring is for insurers and loss adjusters handling a subsidence claim.", "intended_user"),
                            F("Subsidence monitoring uses fixed studs across each crack and a level survey of the building.", "method"), F("Subsidence monitoring ends with a report stating whether movement is continuing.", "deliverable")],
  "Beam calculations for wall removal": [F("Steel beam calculations for removing a load-bearing wall are provided in a form building control accepts.", "deliverable"), F("Beam calculations for a single opening are returned within 7 working days.", "lead_time", 7, "days"),
                                         F("Beam calculations for a single opening cost from 350 pounds.", "price", 350, "GBP"), F("Beam calculations are for homeowners and builders removing an internal wall or chimney breast.", "intended_user"), F("Beam calculations include padstone and bearing details.", "deliverable")],
  "Loft conversion structural design": [F("The loft conversion structural package includes floor, roof and steel beam design with drawings.", "deliverable"), F("The loft conversion structural package is for homeowners, architects and loft companies.", "intended_user"),
                                        F("The loft conversion structural package is returned within 15 working days.", "lead_time", 15, "days"), F("The loft conversion structural package costs from 950 pounds.", "price", 950, "GBP")],
  "Extension structural design": [F("Extension structural design covers foundations, beams and lintels for single and two storey extensions.", "deliverable"), F("Extension structural design is returned within 15 working days.", "lead_time", 15, "days"),
                                  F("Extension structural design costs from 850 pounds.", "price", 850, "GBP"), F("Extension structural design is for homeowners and architects submitting to building control.", "intended_user")],
  "Temporary works design": [F("Temporary works design covers propping, needling and facade retention.", "deliverable"), F("Temporary works design is carried out to BS 5975.", "standard"), F("Temporary works design is for contractors.", "intended_user"),
                             F("A temporary works design is independently checked before issue.", "method"), F("Temporary works design for a single opening is returned within 5 working days.", "lead_time", 5, "days")],
  "Party wall structural advice": [F("Party wall structural advice is given to party wall surveyors on excavation near a neighbour's foundations.", "deliverable"), F("Party wall structural advice is for party wall surveyors and building owners.", "intended_user"),
                                   F("Party wall structural advice is charged at 110 pounds an hour.", "price", 110, "GBP"), F("Harrow & Pike does not act as the party wall surveyor.", "not_for")]},
 "heard": [("whether a crack in a wall is subsidence or settlement", 31), ("whether a structural engineer or a surveyor is needed", 27), ("how much beam calculations cost", 18),
           ("building control wants structural calculations for knocking down a wall", 16), ("mortgage lender asked for a structural engineer's report", 12), ("builder says no calculations are needed for a steel beam", 8)]}


def make(c, co):
    c.execute("delete from tenant where slug=%s", (co["slug"],))
    aid = c.execute("select id from agency where slug='galena-hall'").fetchone()[0]   # clients of Galena Hall (Adrian, 29 December 2026), so its people can switch to them; not under the self-test agency, which must see one company only
    tid = c.execute("insert into tenant (slug, name, describes, region, own_domain, agency_id, settings, country) values (%s,%s,%s,'the United Kingdom',%s,%s,'{\"test\": true}','GB') returning id",
                    (co["slug"], co["name"], co["describes"], co["domain"], aid)).fetchone()[0]
    c.execute("insert into tracker_state (tenant_id, config) values (%s,%s)", (tid, json.dumps({"daily_cap_usd": 2.0})))
    did = c.execute("insert into document (tenant_id, kind, title, body) values (%s,'note',%s,%s) returning id", (tid, co["doc"], "\n".join(f[0] for fs in co["items"].values() for f in fs))).fetchone()[0]
    n = 0
    for name, facts in co["items"].items():
        eid = c.execute("insert into entity (tenant_id, kind, relation, name, slug, status) values (%s,'product','own',%s,%s,'active') returning id", (tid, name, re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"))).fetchone()[0]
        for s, a, v, u in facts:
            fid = c.execute("insert into fact (tenant_id, entity_id, statement, attribute, value_num, unit, kind, on_word_of) values (%s,%s,%s,%s,%s,%s,%s,'a fixture, not a real fact') returning id", (tid, eid, s, a, v, u, "specification" if v is not None else "company_statement")).fetchone()[0]
            c.execute("insert into fact_source (tenant_id, fact_id, document_id, quote) values (%s,%s,%s,%s)", (tid, fid, did, s)); n += 1
    c.execute("select apply_policy(%s)", (tid,))                 # facts are accepted by the company's verification policy, as for any company, never directly
    for p, k in co["heard"]:
        c.execute("insert into heard_problem (tenant_id, problem, n_threads) values (%s,%s,%s)", (tid, p, k))
    c.commit()
    return len(co["items"]), n


if __name__ == "__main__":
    c = db.connect()
    if "--remove" in sys.argv:
        for co in (DRYERS, ENGINEERS):
            c.execute("delete from tenant where slug=%s", (co["slug"],))
        c.commit(); print("FIXTURE SUMMARY: both made-up companies removed"); sys.exit()
    for co in (DRYERS, ENGINEERS):
        print("%s: %d things it sells, %d facts" % ((co["slug"],) + make(c, co)))
    print("FIXTURE SUMMARY: two made-up companies in other trades are in place; no member can see them")
