#!/usr/bin/env python3
"""Nothing in the product may assume the first client's trade. Adrian, 28 December 2026: the processes and ideas for
Lisclare should be equally valid for a maker of hand dryers or an engineering consultancy.

What this changes: the audience named in prompts (carer, clinician, patient) becomes "the people who buy, specify or
use what the company sells"; examples are drawn from three unlike trades so none leaks into the output; a service is
held and read the same way as a product; hard-coded maker names and product nouns are replaced by what the tenant's
own records say. Idempotent, anchor-checked: any mismatch aborts before anything is written."""
import pathlib, sys

T = pathlib.Path(__file__).resolve().parents[1]
APP = T.parent / "app"
files = {}


def rep(path, a, b, what):
    s = files.setdefault(path, path.read_text())
    if s.count(a) != 1:
        sys.exit("%s: anchor %r found %d times: nothing written" % (path.name, what, s.count(a)))
    files[path] = s.replace(a, b)


if "ANY_TRADE" in (T / "truth.py").read_text():
    sys.exit("already applied")

# ---- truth.py: the reader
p = T / "truth.py"
rep(p, '''         "intended_user", "not_for", "setting", "instruction", "feature", "other"]''',
    '''         "capacity", "power", "noise_level", "energy_use", "speed", "price", "lead_time", "coverage_area", "accreditation",
         "deliverable", "sector", "method",
         "intended_user", "not_for", "setting", "instruction", "feature", "other"]
ANY_TRADE = True                                              # the attribute list serves a physical product and a service alike; nothing below names a trade''', "attrs")
rep(p, '''NOT_COMPARED = {"feature", "other", "instruction", "sizes", "variant", "included", "accessory", "compatibility",''',
    '''NOT_COMPARED = {"feature", "other", "instruction", "sizes", "variant", "included", "accessory", "compatibility", "deliverable", "sector", "method", "coverage_area", "accreditation",''', "not compared")
rep(p, '''READ_SYSTEM = """You read part of one company document and list the facts it states about the company's products.''',
    '''READ_SYSTEM = """You read part of one company document and list the facts it states about what the company sells: its products,
or its services where it sells services. A service is listed and treated exactly as a product is.''', "read head")
rep(p, '''Use "new:<name>" for a product, range or accessory the document names that is not''', '''Use "new:<name>" for a product, service, range or accessory the document names that is not''', "new")
rep(p, '''- Keep what a customer, carer or therapist would check or ask about: capacities, dimensions, weights, variants,
  what is included, compatibility, standards, warranties, lifespans, washing and cleaning, sizes, who it is for
  and who it is not for, and instructions that are particular to this product.''',
    '''- Keep what someone buying, specifying or using it would check or ask about. For a product: capacities,
  dimensions, weights, performance figures, variants, what is included, compatibility, standards, warranties,
  lifespans, care and cleaning, sizes, prices where stated. For a service: what is delivered, the method, the
  sectors and sizes of job it is for, where it is offered, accreditations and qualifications, how long it takes,
  prices where stated. For both: who it is for, who it is not for, and instructions particular to it.''', "keep")
rep(p, '''            ("Power", ("battery", "charge_time")),''', '''            ("Power and performance", ("battery", "charge_time", "capacity", "power", "noise_level", "energy_use", "speed")),
            ("Scope, delivery and credentials", ("deliverable", "method", "sector", "coverage_area", "accreditation", "lead_time", "price")),''', "headings")

# ---- context.py: the product page writer and the judge
p = T / "context.py"
rep(p, '''        ("Standards, warranty and lifespan", ("standard", "warranty", "lifespan", "ip_rating", "inspection_interval", "service_interval")),''',
    '''        ("Standards, warranty and lifespan", ("standard", "warranty", "lifespan", "ip_rating", "inspection_interval", "service_interval")),
        ("Performance", ("capacity", "power", "noise_level", "energy_use", "speed")),
        ("Scope, delivery and credentials", ("deliverable", "method", "sector", "coverage_area", "accreditation", "lead_time", "price")),''', "spec")
rep(p, '''"included": "Included", "accessory": "Accessory"}''', '''"included": "Included", "accessory": "Accessory",
         "capacity": "Capacity", "power": "Power", "noise_level": "Noise level", "energy_use": "Energy use", "speed": "Speed", "price": "Price", "lead_time": "Lead time",
         "coverage_area": "Area covered", "accreditation": "Accreditation", "deliverable": "What is delivered", "sector": "Sectors", "method": "Method"}''', "labels")
rep(p, '''- Write for a buyer, a clinician or a carer deciding whether this product fits. Say what problem it solves in their
  terms, then the fact that shows it.
- A pain is the customer's difficulty, not a feature turned round. "Afraid of falling out of bed at night" is a pain.
  "Needs a low bed" is not. Give a pain only where a fact shows the product addresses it.''',
    '''- Write for the person deciding whether this fits: whoever buys it, specifies it or uses it. The product may be
  a service. Say what problem it solves in their terms, then the fact that shows it.
- A pain is the customer's difficulty, not a feature turned round. "Paper towels run out and the bins overflow by
  noon" is a pain. "Needs a hand dryer" is not. "Afraid of falling out of bed at night" is a pain. "Needs a low
  bed" is not. Give a pain only where a fact shows the product addresses it.''', "write for")
rep(p, '''"a problem the buyer, carer or patient has, in the words they would use on a forum''', '''"a problem the buyer or user has, in the words they would use on a forum''', "pain")
rep(p, '''"a question a buyer, clinician or carer would really ask"''', '''"a question someone buying, specifying or using it would really ask"''', "faq")
rep(p, '''"which means buyers can ...", "so carers can ...",''', '''"which means buyers can ...", "so staff can ...",''', "judge 1")
rep(p, '''"It", "the bed", "the sling" and the like mean that product or company''', '''"It", "the unit", "the service" and the like mean that product or company''', "judge 2")
rep(p, '''"Not suitable for: patients without good upper body strength"
passes on a fact saying the product requires good upper body strength.''', '''"Not suitable for: washrooms without a mains supply"
passes on a fact saying the product requires a mains supply.''', "judge 3")

# ---- problems.py
p = T / "problems.py"
rep(p, '''in the plain words a carer, patient or care worker would use.''', '''in the plain words of the person who has it, not a catalogue's.''', "problems")

# ---- answers.py
p = T / "answers.py"
rep(p, '''Leave out public bodies and charities (the NHS, a council, Age UK), marketplaces named only as a place to''',
    '''Leave out public bodies, regulators, trade bodies and charities, marketplaces named only as a place to''', "brand")
rep(p, '''  importance  5 = a wrong answer risks injury; 4 = a wrong answer means the wrong product is bought; 3 = a buyer''',
    '''  importance  5 = a wrong answer risks injury, a breach of the law or a serious loss; 4 = a wrong answer means the
              wrong product or service is bought; 3 = a buyer''', "importance")
rep(p, '''how a buyer, carer or clinician would ask an AI assistant''', '''how someone buying, specifying or using it would ask an AI assistant''', "question")
rep(p, '''type it: 2 to 4 words, for example "hospital bed weight limit" or "hoist sling sizes"''', '''type it: 2 to 4 words, for example "hospital bed weight limit" or "hand dryer noise level"''', "topic eg")
rep(p, '''for example "devon mattress" or "golvo hoist". The same for every item.''', '''for example "devon mattress" or "airblade hand dryer". The same for every item.''', "name eg")
rep(p, '''different problem; plain words, as a carer or buyer would ask; each asks what to buy or who supplies it, not for
medical advice.''', '''different problem; plain words, as the buyer or user would ask; each asks what to buy or who supplies it, not for
advice that only a professional who knows the person's own case could give.''', "category")
rep(p, '''buyer (a family carer, a care home manager, an occupational therapist); plain words; each asks what to buy or who
supplies it, not for medical advice.''', '''buyer (the different kinds of person who buy, specify or use what this company sells); plain words; each asks what to
buy or who supplies it, not for advice that only a professional who knows the person's own case could give.''', "extend")
rep(p, '''        names = co + ([re.sub(r"^(burmeier|baxter liko|baxter|liko|system romedic)\\s+", "", q[5], flags=re.I)] if q[5] else [])''',
    '''        names = co + ([re.sub(makers, "", q[5], flags=re.I)] if q[5] else [])''', "makers use")
rep(p, '''    co = [ctx.tenant["name"]]
    for i, (q, eng, text, urls, model, err) in enumerate(rows):''',
    '''    co = [ctx.tenant["name"]]
    # a supplied product is often written without its maker's name, so the maker's name is taken off before looking for it. The makers are this company's own brand records.
    mk = sorted((r[0] for r in c.execute("select name from entity where tenant_id=%s and kind='brand' and status='active' union select a.alias from entity_alias a join entity e on e.id=a.entity_id where e.tenant_id=%s and e.kind='brand'", (ctx.tid, ctx.tid)).fetchall() if r[0] and len(r[0]) > 2), key=len, reverse=True)
    makers = r"^(%s)\\s+" % "|".join(re.escape(m) for m in mk) if mk else r"^\\b$"
    for i, (q, eng, text, urls, model, err) in enumerate(rows):''', "makers")

# ---- onboard.py
p = T / "onboard.py"
rep(p, '''each ONE plain plural noun in lower case, such as 'hoists' or 'beds'. No two that overlap."''', '''each ONE plain plural noun in lower case, such as 'hoists', 'dryers' or 'surveys'. For a company that sells services, the kinds of service. No two that overlap."''', "families")
rep(p, ''' | {"bed", "hoist", "sling", "mattress", "chair", "the", "and", "mobile", "profiling", "electric"}''', ''' | {"the", "and", "for", "with"}''', "generic")

rep(p, """Write them as a worried family member would in a forum post, not as a catalogue would: the plain noun for each kind of product ('mattress', 'hoist'), the parts and accessories people ask about by name ('bed rails'), the harm or difficulty the products exist to prevent ('pressure sores', 'falling out of bed'), the people and settings (carer, care home), and""",
    """Write them as the person with the problem would in a forum post, not as a catalogue would: the plain noun for each kind of product or service ('mattress', 'hand dryer', 'structural survey'), the parts and accessories people ask about by name, the harm or difficulty the company's work exists to prevent ('pressure sores', 'wet floors', 'cracks in a wall'), the people and settings it is bought for, and""", "filter words")

# ---- forum.py
p = T / "forum.py"
rep(p, '''e.g. "carer cannot fit the sling alone".''', '''e.g. "cannot fit it alone" or "dryer too loud for the room next door".''', "pain eg")

# ---- app.js
p = APP / "app.js"
rep(p, '''They are what a carer, patient or professional would type when they have one of your pain points.''', '''They are what one of your customers would type when they have one of your pain points.''', "set-up copy")

for path, s in files.items():
    path.write_text(s)
print("applied to", ", ".join(sorted(x.name for x in files)))
