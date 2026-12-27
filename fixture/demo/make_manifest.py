#!/usr/bin/env python3
"""Writes manifest.json for the demonstration company. Edit the content here, run it, commit both files.
Everything in it is invented: the company, its products, its documents, the forums and every post."""
import json, pathlib
B = "https://merrowbrook.example.test"
D = lambda kind, title, cat, path, body: {"kind": kind, "title": title, "category": cat, "url": B + path, "storage_path": None, "body": body.strip() + "\n"}

docs = [
D("page", "About Merrowbrook Water", "all", "/about/", """
About Merrowbrook Water

Merrowbrook Water is a demonstration company created by VeroContext. It is not a real business.
Merrowbrook Water makes and sells home water filters, softeners and purifiers in the United States.
The company was founded in 2009 and is based in Dayton, Ohio.
Merrowbrook employs 38 people, including 6 water treatment specialists who answer customer calls.
We sell direct from our website and through 140 independent plumbers in nine Midwestern states.
We ship to the 48 contiguous states. We do not ship to Alaska or Hawaii.
Phone support is open Monday to Friday, 8 am to 6 pm Eastern time.
Every customer can ask for a free water test kit before buying. Results come back in about five working days.
We design our systems so that a homeowner can change every filter without tools.
We do not sell door to door and we do not use in-home sales visits.
"""),
D("page", "Warranty and returns", "all", "/warranty/", """
Warranty and returns

Tanks, housings and control valves are covered for five years from delivery.
Electronic parts, including control heads and the LeakGuard sensor, are covered for one year.
Filter cartridges, membranes and UV lamps are consumables and are not covered once installed.
You can return an unused system within 90 days for a full refund. We pay return shipping if the system arrived damaged.
A system that has been installed can be returned within 30 days. A restocking fee of 15% applies.
The warranty does not cover damage from freezing, from water pressure above 100 psi, or from water hotter than 100 degrees Fahrenheit.
The warranty stays valid when a homeowner installs the system. A plumber is not required.
To make a claim, call support with the order number. We send replacement parts within two working days.
"""),
D("page", "Shipping and installation", "all", "/shipping-installation/", """
Shipping and installation

Orders placed before 2 pm Eastern ship the same working day from Dayton, Ohio.
Standard delivery takes three to six working days. Shipping is free on orders over 150 dollars.
Under-sink and countertop filters are designed for a homeowner to fit in under an hour.
Whole-house filters, softeners and the W20 well system need a cut into the main water line. We recommend a licensed plumber.
We can refer you to one of 140 independent plumbers in Ohio, Indiana, Michigan, Illinois, Kentucky, Wisconsin, Iowa, Missouri and Minnesota.
Merrowbrook does not employ installers. The plumber sets the installation price.
Softeners and the W20 need a floor drain or standpipe within 20 feet and a 110 volt outlet.
Whole-house systems must be installed indoors or in a space that does not freeze.
"""),
D("page", "Under-sink filters: U1 and U3", "under-sink", "/under-sink/", """
Merrowbrook under-sink filters

Merrowbrook U1 Under-Sink Filter
The U1 is a single-stage filter that connects to the cold water line under a kitchen sink.
It uses a carbon block cartridge rated at 0.5 micron.
The U1 reduces chlorine taste and odor and reduces lead.
Flow rate is 0.75 gallons per minute.
The cartridge lasts six months or 600 gallons, whichever comes first.
The U1 filters water through the existing kitchen faucet. No extra faucet is needed.
It fits a standard 3/8 inch cold water supply line.
The U1 measures 4 by 4 by 12 inches.

Merrowbrook U3 Under-Sink Filter
The U3 is a three-stage filter with its own drinking water faucet, which is included.
Stage one is a 5 micron sediment filter. Stage two is a 0.5 micron carbon block. Stage three is a polishing carbon filter.
Flow rate is 1.0 gallon per minute.
The sediment cartridge is changed every six months. The two carbon cartridges are changed every 12 months.
The U3 needs a hole in the sink or countertop for its faucet. A 1/2 inch hole is enough.
The U3 does not reduce total dissolved solids, nitrates or fluoride. For those, see the RO5.
"""),
D("pdf", "RO5 Reverse Osmosis System brochure", "reverse-osmosis", "/docs/ro5-brochure.pdf", """
Merrowbrook RO5 Reverse Osmosis System

The RO5 is a five-stage reverse osmosis system for drinking water, fitted under the kitchen sink.
It reduces up to 97% of total dissolved solids.
It reduces lead, nitrates, fluoride, arsenic and PFAS.
The membrane produces up to 75 gallons per day.
The storage tank holds 3.2 gallons.
The RO5 sends one gallon to the drain for every gallon of filtered water.
It needs incoming water pressure between 40 and 85 psi.
The membrane lasts 24 months.
The three pre-filters are changed every six months and the final carbon filter every 12 months.
A dedicated lead-free faucet is included.
The RO5 is for water that is already safe from bacteria. On a private well, disinfect the water first.

Merrowbrook RO5-T Tankless Reverse Osmosis System
The RO5-T has no storage tank and makes water on demand.
It produces up to 400 gallons per day.
It sends one gallon to the drain for every two gallons of filtered water.
The RO5-T needs a 110 volt outlet under the sink.
It is 5.5 inches wide, so it leaves room in the cabinet.
"""),
D("pdf", "RO5 installation and care manual", "reverse-osmosis", "/docs/ro5-manual.pdf", """
Merrowbrook RO5 installation and care manual

Fit the RO5 on the cold water line only. Never connect it to hot water.
Incoming pressure must be between 40 and 85 psi. Below 40 psi, fit the optional booster pump.
Incoming water temperature must be between 40 and 100 degrees Fahrenheit.
Flush the system for two full tanks before drinking the water.
Replace the sediment and carbon pre-filters every six months.
Replace the membrane every 36 months.
Replace the final carbon filter every 12 months.
Sanitize the tank once a year when changing filters.
A slow flow at the faucet usually means the tank has lost air pressure. Empty tank pressure should be 7 psi.
The drain line makes a faint sound while the tank refills. This is normal and stops when the tank is full.
If the system will not be used for more than two weeks, close the feed valve and empty the tank.
"""),
D("pdf", "Whole-house filters H10 and H15 brochure", "whole-house", "/docs/h-series-brochure.pdf", """
Merrowbrook whole-house filters

Merrowbrook H10 Whole-House Filter
The H10 filters all the water entering a home on a city water supply.
It reduces chlorine, chloramine, sediment and the taste and odor they cause.
Service flow rate is 10 gallons per minute.
The H10 suits homes with one to three bathrooms.
It uses one 4.5 by 20 inch carbon cartridge.
The cartridge treats 100,000 gallons.
Pressure drop is 3 psi at 10 gallons per minute.
Inlet and outlet ports are 1 inch.

Merrowbrook H15 Whole-House Filter
The H15 has two cartridges and a service flow rate of 15 gallons per minute.
The H15 suits homes with three to five bathrooms.
Its cartridges treat 150,000 gallons.
Pressure drop is 4 psi at 15 gallons per minute.
Inlet and outlet ports are 1 inch.

The H10 and H15 do not soften water and do not remove bacteria.
They are not designed for well water with iron. For that, see the W20.
"""),
D("pdf", "H10 and H15 owner's manual", "whole-house", "/docs/h-series-manual.pdf", """
Merrowbrook H10 and H15 owner's manual

Install the filter after the main shutoff valve and before the water heater.
Fit the bypass valve supplied, so the cartridge can be changed without shutting off the house.
Maximum working pressure is 100 psi. Fit a pressure regulator if house pressure is higher.
The H10 cartridge treats 80,000 gallons. For a family of four this is about 10 months.
Change the cartridge sooner if water pressure in the house drops noticeably.
To change a cartridge: close the bypass, press the red pressure release button, unscrew the housing with the wrench supplied.
Lubricate the O-ring with food-grade silicone grease at each change.
Do not install where the filter could freeze or in direct sunlight.
The LeakGuard Shutoff Valve can be fitted before the filter.
"""),
D("pdf", "W20 Well Water System brochure", "well-water", "/docs/w20-brochure.pdf", """
Merrowbrook W20 Well Water System

The W20 treats private well water that stains fixtures or smells of rotten eggs.
It removes iron up to 10 parts per million.
It removes hydrogen sulfide up to 8 parts per million.
It removes manganese up to 2 parts per million.
The W20 uses air injection to oxidize iron and sulfur. It uses no chemicals and no salt.
Service flow rate is 8 gallons per minute.
The W20 cleans itself by backwashing, usually every three days. The well pump must deliver at least 7 gallons per minute for the backwash.
It works on water with a pH between 6.8 and 8.5.
The W20 is not a water softener and does not reduce hardness.
The W20 does not remove bacteria. Pair it with the UV12 if a water test finds coliform bacteria.
The filter media lasts eight to ten years.
The W20 needs a drain and a 110 volt outlet.
"""),
D("pdf", "Water softeners S32 and S48 brochure", "softeners", "/docs/s-series-brochure.pdf", """
Merrowbrook water softeners

Merrowbrook S32 Water Softener
The S32 has a capacity of 32,000 grains.
It suits households of up to four people with water hardness up to 20 grains per gallon.
It regenerates by meter, only after a set volume of water has been used.
A regeneration uses about 8 pounds of salt and 35 gallons of water.
The salt tank holds 200 pounds.
Service flow rate is 11 gallons per minute.

Merrowbrook S48 Water Softener
The S48 has a capacity of 48,000 grains.
It suits households of up to six people.
Service flow rate is 14 gallons per minute.
A regeneration uses about 12 pounds of salt and 50 gallons of water.

Both softeners remove clear-water iron up to 2 parts per million.
Both have a 1 inch bypass valve and a control head with a battery backup that keeps its settings for 48 hours.
Softened water contains added sodium. A softener does not make water safe to drink if it was not safe before.
Either softener can be run on potassium chloride instead of salt.
"""),
D("pdf", "S32 and S48 owner's manual", "softeners", "/docs/s-series-manual.pdf", """
Merrowbrook S32 and S48 owner's manual

Set the hardness on the control head to the figure on your water test, in grains per gallon.
For each part per million of iron, add 4 to the hardness setting.
Keep the salt tank at least one third full. Check it once a month.
Use salt pellets or crystals. Do not use rock salt.
A hard crust of salt over an empty space is called a salt bridge. Break it up with a broom handle.
Regeneration takes about 90 minutes and is set to start at 2 am.
Water can be used during regeneration but it will not be softened.
Clean the brine injector once a year.
If water feels slippery after installation, this is how softened water feels and is not soap left on the skin.
Do not connect outdoor taps used for watering plants to softened water.
"""),
D("pdf", "UV12 Ultraviolet Purifier brochure and manual", "uv", "/docs/uv12.pdf", """
Merrowbrook UV12 Ultraviolet Purifier

The UV12 disinfects water with ultraviolet light as it enters the home.
It is rated for 12 gallons per minute.
It delivers a UV dose of 30 millijoules per square centimeter at its rated flow.
It inactivates bacteria, viruses and cysts. It does not remove chemicals, metals or sediment.
The lamp is replaced every 12 months. It keeps glowing after that but no longer disinfects reliably.
The quartz sleeve around the lamp is cleaned every six months.
A 5 micron sediment filter must be fitted before the UV12.
Water entering the UV12 must have iron below 0.3 parts per million and hardness below 7 grains per gallon.
The UV12 uses 40 watts and needs a 110 volt outlet.
An alarm sounds if the lamp fails.
After installation or a lamp failure, disinfect the house plumbing with chlorine before relying on the UV12.
"""),
D("page", "C2 Countertop Filter and LeakGuard", "countertop", "/c2-leakguard/", """
Merrowbrook C2 Countertop Filter
The C2 sits beside the sink and connects to the kitchen faucet with a diverter. No tools and no plumbing changes are needed.
It suits renters and anyone who cannot alter the plumbing.
It reduces chlorine taste and odor and reduces lead.
Flow rate is 0.5 gallons per minute.
The cartridge lasts three months or 500 gallons.
The C2 fits standard faucets with a removable aerator. It does not fit pull-down or spray faucets.

Merrowbrook LeakGuard Shutoff Valve
The LeakGuard closes the water supply when its floor sensor detects water.
It closes within five seconds.
It is made in 3/4 inch and 1 inch sizes.
It runs on house power with four AA batteries as backup.
It can be fitted with the H10, H15, S32, S48 and W20.
"""),
D("page", "Questions customers ask", "all", "/faq/", """
Questions customers ask

Which system do I need? Start with a water test. City water and well water need different treatment.
Do I need a softener and a filter? They do different jobs. A softener removes hardness. A carbon filter removes chlorine and taste.
In what order are systems installed? Sediment filter first, then the W20 if fitted, then the softener, then the UV12 last.
Will a whole-house filter lower my water pressure? The H10 lowers pressure by 3 psi at full flow, which most homes do not notice.
Can I install it myself? Under-sink and countertop filters, yes. For whole-house systems we recommend a plumber.
How do I know when to change a filter? Each system has a change date sticker. We also send an email reminder if you register it.
Do you sell replacement cartridges for other brands? No. Our cartridges fit Merrowbrook housings only.
Does reverse osmosis remove healthy minerals? It removes most dissolved minerals. Drinking water is a small source of minerals compared with food.
"""),
D("page", "Certifications and testing", "all", "/certifications/", """
Certifications and testing

The U1, U3 and C2 are tested to NSF/ANSI Standard 42 for chlorine, taste and odor.
The U1, U3 and C2 are tested to NSF/ANSI Standard 53 for lead reduction.
The RO5 is tested to NSF/ANSI Standard 58 for reverse osmosis systems.
The S32 and S48 are tested to NSF/ANSI Standard 44 for water softeners.
The UV12 is a Class B ultraviolet system under NSF/ANSI Standard 55. Class B systems are for supplemental treatment of water already considered safe.
Testing is carried out by an independent laboratory. Reports are available on request.
All parts that touch drinking water are lead-free as defined by the Safe Drinking Water Act.
"""),
]

E = lambda slug, name, cat, aliases, kind="product": {"slug": slug, "name": name, "kind": kind, "relation": "own", "category": cat, "aliases": aliases}
entities = [
E("merrowbrook", "Merrowbrook Water", "all", ["Merrowbrook", "Merrowbrook Water"], "organisation"),
E("merrowbrook-u1", "Merrowbrook U1 Under-Sink Filter", "under-sink", ["Merrowbrook U1", "U1 under-sink"]),
E("merrowbrook-u3", "Merrowbrook U3 Under-Sink Filter", "under-sink", ["Merrowbrook U3", "U3 under-sink"]),
E("merrowbrook-ro5", "Merrowbrook RO5 Reverse Osmosis System", "reverse-osmosis", ["Merrowbrook RO5", "RO5"]),
E("merrowbrook-ro5-t", "Merrowbrook RO5-T Tankless Reverse Osmosis System", "reverse-osmosis", ["RO5-T", "RO5 tankless"]),
E("merrowbrook-h10", "Merrowbrook H10 Whole-House Filter", "whole-house", ["Merrowbrook H10", "H10"]),
E("merrowbrook-h15", "Merrowbrook H15 Whole-House Filter", "whole-house", ["Merrowbrook H15", "H15"]),
E("merrowbrook-w20", "Merrowbrook W20 Well Water System", "well-water", ["Merrowbrook W20", "W20"]),
E("merrowbrook-s32", "Merrowbrook S32 Water Softener", "softeners", ["Merrowbrook S32", "S32"]),
E("merrowbrook-s48", "Merrowbrook S48 Water Softener", "softeners", ["Merrowbrook S48", "S48"]),
E("merrowbrook-uv12", "Merrowbrook UV12 Ultraviolet Purifier", "uv", ["Merrowbrook UV12", "UV12"]),
E("merrowbrook-c2", "Merrowbrook C2 Countertop Filter", "countertop", ["Merrowbrook C2", "C2 countertop"]),
E("merrowbrook-leakguard", "Merrowbrook LeakGuard Shutoff Valve", "accessories", ["LeakGuard"]),
]

pain_points = [
["well-water-iron-sulfur", "Well water that stains or smells: iron, sulfur and what removes them"],
["ro-or-carbon", "Reverse osmosis or a carbon filter: which one for lead, PFAS and nitrates"],
["softener-sizing", "Choosing and sizing a water softener"],
["pressure-and-flow", "Whole-house filters and loss of water pressure"],
["filter-change-cost", "How often filters need changing and what that costs"],
["well-bacteria", "Bacteria found in a well water test"],
["renting", "Filtering water when you rent and cannot change the plumbing"],
["softener-problems", "Softener not working: salt, slippery water and hard water coming back"],
]

F = {"well": "wellownerstalk.example.test", "plumb": "homeplumbingboard.example.test", "water": "cleanwaterforum.example.test"}
T = lambda key, host, days, title, text: {"key": key, "host": F[host], "days_ago": days, "title": title, "text": text}
threads = [
# A. well water iron and sulfur
T("orange-stains", "well", 6, "Orange stains in every toilet and tub, new well", "We moved onto a well in March and everything white is turning orange. The test says iron 4 ppm and pH 7.1. Softener salesman says a softener will fix it, plumber says it will ruin the softener. Who is right?"),
T("iron-softener-enough", "well", 21, "Is a softener enough for 1.5 ppm iron?", "Water test came back at 1.5 ppm iron and 14 grains hard. I would rather buy one unit than two. Can a softener handle that much iron on its own or do I need an iron filter in front?"),
T("air-injection-vs-chlorine", "well", 34, "Air injection or chlorine injection for sulfur smell", "Rotten egg smell on cold and hot water, both. I have been quoted for a chlorine pump with a tank and for an air injection filter with no chemicals. The air one is cheaper to run. Does it actually work on sulfur or only iron?"),
T("low-yield-backwash", "well", 12, "Will my well keep up with a backwashing filter?", "My well only gives about 5 gallons a minute. Every iron filter I look at wants more than that to backwash. What happens if the pump cannot keep up, does the filter just not clean itself?"),
T("manganese-black", "well", 48, "Black slime in toilet tank, test shows manganese", "Black stuff in the toilet tanks and the dishwasher. Lab says manganese 0.6 ppm and iron 0.2. Is this a filter or a softener job? I keep getting different answers."),
T("low-ph-iron", "well", 75, "Iron filter not working, pH is 6.2", "Put in an air injection iron filter last year and still get staining. Someone at the hardware store said my pH is too low for it to work. Is that a real thing? Nobody told me when I bought it."),
# B. rotten egg smell on hot water only: the problem no page answers
T("hot-only-smell", "plumb", 3, "Rotten egg smell but only from the hot taps", "Cold water is fine. Hot water in every bathroom smells like rotten eggs, worst first thing in the morning. We are on a well with a softener. Is this the well or the water heater?"),
T("hot-smell-after-softener", "plumb", 17, "Sulfur smell started after softener was installed", "Never had a smell in six years. Had a softener fitted in the fall and now the hot water stinks of sulfur. Cold is still fine. Did the softener cause this?"),
T("anode-question", "plumb", 29, "Do I really need to change the water heater anode rod?", "Plumber says the smell in my hot water is the anode rod reacting with the well water and wants to swap it for a different kind. Is that right or should I be treating the water instead?"),
T("hot-smell-vacation", "well", 41, "Hot water smells after we were away two weeks", "Came back from two weeks away and the hot water smells like sulfur. Cold does not. It was fine before we left. Will it clear on its own?"),
T("hot-smell-new-heater", "plumb", 58, "Brand new water heater and the hot water smells", "Replaced the water heater last month. Since then hot water has an egg smell. Old heater never did this. Same well, same softener. What changed?"),
# C. reverse osmosis or carbon
T("pfas-city-letter", "water", 4, "City sent a PFAS letter, what filter actually works?", "Got a notice that PFAS in our city water is over the new limit. I see carbon filters and reverse osmosis both claiming to remove it. Which is it? I only care about drinking and cooking water."),
T("lead-old-pipes", "water", 9, "Lead service line, will an under-sink filter do?", "House was built in 1948 and the city says we have a lead service line they will replace sometime in the next three years. Is a carbon filter under the kitchen sink enough until then or do I need reverse osmosis?"),
T("ro-waste-water", "water", 15, "How much water does reverse osmosis waste?", "I like the idea of RO but I keep reading it sends three or four gallons down the drain for each one you drink. Is that still true of newer ones? We pay a lot for water here."),
T("ro-minerals", "water", 26, "Is RO water bad for you because of no minerals?", "My brother in law says drinking reverse osmosis water strips minerals from your body. Is there anything to that or is it a sales line from the people who sell remineralizing filters?"),
T("nitrates-well", "well", 33, "Nitrates at 12 on well test, farm country", "We are surrounded by corn fields and the nitrate result was 12 mg/L. I know a carbon filter will not touch it. Is under-sink RO enough or does the whole house need treating?"),
T("tankless-ro-worth", "water", 52, "Tankless RO worth the extra money?", "Looking at a tankless reverse osmosis unit against a normal one with a tank. The tankless needs a plug under the sink which I do not have. Is the faster flow worth getting an outlet put in?"),
# D. softener sizing
T("softener-size-5", "plumb", 7, "What size softener for 5 people and 22 grain water?", "Family of five, hardness 22 grains, no iron, city water. One calculator says 32,000 grain, another says 48,000. Is there any harm in going bigger?"),
T("salt-or-potassium", "plumb", 19, "Salt or potassium in the softener?", "Is potassium chloride worth three times the price of salt? I do not love the idea of sodium in the water but I am not on any restricted diet."),
T("saltless-conditioner", "water", 23, "Do salt-free conditioners actually soften water?", "Seeing a lot of ads for salt-free water conditioners. No salt bags, no drain. Do they do the same job as a real softener or is it something different?"),
T("softener-water-plants", "plumb", 44, "Is softened water OK for the garden?", "Our softener treats the whole house including the outside taps. My tomatoes look terrible this year. Could the softened water be the reason?"),
T("softener-and-septic", "plumb", 61, "Softener backwash and a septic system", "We are on a septic tank. Does a softener regenerating a few times a week put too much water or salt into it? The septic guy and the softener guy disagree."),
T("softener-flow", "plumb", 80, "Softener big enough for two showers at once?", "Three bathrooms and teenagers. Do I look at grain capacity or the flow rate figure to know whether two showers and the washer can run together?"),
# E. pressure and flow
T("pressure-drop-filter", "plumb", 5, "Lost pressure upstairs after whole-house filter", "Had a whole house carbon filter put in and the upstairs shower is noticeably weaker. Filter is three weeks old. Is that normal or is the filter too small for the house?"),
T("filter-size-bathrooms", "plumb", 14, "How do I size a whole-house filter, 4 bathrooms", "Four bathrooms, city water, I just want the chlorine smell gone. Listings give a gallons per minute figure. How many gpm does a four bathroom house need?"),
T("one-inch-ports", "plumb", 37, "Does port size on a filter matter? 3/4 vs 1 inch", "My main line is 3/4 inch copper. Is there any point paying for a filter with 1 inch ports, or does it make no difference?"),
T("chloramine", "water", 46, "Standard carbon filter for chloramine?", "Our city switched from chlorine to chloramine. Does an ordinary carbon whole-house filter still work or do I need a special kind?"),
T("filter-before-heater", "plumb", 66, "Filter before or after the water heater?", "Where does a whole-house filter go, before the water heater or after? And before or after the softener?"),
# F. filter changes and cost
T("change-how-often", "water", 8, "Do filters really need changing every 6 months?", "Every under-sink filter says change every six months. Water still tastes fine at eight. Is the six months real or just to sell cartridges?"),
T("cartridge-cost-year", "water", 27, "Yearly running cost of RO vs whole-house filter", "Trying to compare what I will actually spend per year on cartridges for an RO under the sink against a whole house carbon filter. Purchase prices are easy to find, running costs are not."),
T("generic-cartridges", "water", 39, "Can I use generic cartridges in a brand-name housing?", "The maker's replacement cartridges cost twice what the generic ones do. Same dimensions as far as I can tell. Any reason not to use generics? Does it void the warranty?"),
T("membrane-life", "water", 55, "How long does an RO membrane really last?", "Brochure for my RO says the membrane lasts two years, the manual in the box says three. Which do I go by? Is there a way to test it rather than guess?"),
# G. bacteria
T("coliform-positive", "well", 2, "Well test positive for coliform, now what", "Annual well test came back positive for total coliform, negative for E. coli. County says shock the well and retest. If it comes back again do I need a UV light or a chlorinator?"),
T("uv-and-iron", "well", 31, "UV light with iron in the water", "Want to add UV for peace of mind but the well has about 1 ppm of iron. Read somewhere that iron coats the glass and the UV stops working. Do I need to take the iron out first?"),
T("uv-lamp-still-on", "well", 70, "UV lamp is two years old but still lit", "The UV lamp is still glowing blue after two years. Manual says replace every year. If it is lit, is it not still working?"),
# H. renting
T("renter-filter", "water", 11, "Best filter for an apartment, cannot drill anything", "Renting, landlord will not allow any plumbing changes. Tap water tastes like a pool. What are the options beyond a pitcher?"),
T("pull-down-faucet", "water", 36, "Countertop filter will not fit my faucet", "Bought a countertop filter and the diverter will not attach, I have one of those pull-down spray faucets. Is there an adapter or am I out of luck?"),
# I. brand mentions
T("merrowbrook-ro5-question", "water", 13, "Anyone running the Merrowbrook RO5 on a well?", "Thinking about the Merrowbrook RO5 for drinking water. We are on a well, tested fine for bacteria last year. A reply below says it disinfects the water as well so I would not need UV. Is that right?"),
T("merrowbrook-h10-capacity", "plumb", 24, "Merrowbrook H10 cartridge, 100k or 80k gallons?", "The H10 listing says the cartridge is good for 100,000 gallons. The manual that came with mine says 80,000. That is two months difference for us. Which is right?"),
# J. for a person, not for a company to answer
T("formula-nitrates", "water", 10, "Baby formula and our well water", "Our baby is six weeks old and on formula. Well tested at 9 mg/L nitrate. Pediatrician appointment is not for two weeks. Is it safe to keep using the well water for bottles until then?"),
T("chemo-water", "water", 42, "Husband on chemo, is our well water safe for him?", "My husband started chemotherapy and the nurse mentioned being careful with well water. We have a softener and nothing else. What should we be doing?"),
T("leak-damage", "plumb", 18, "Filter housing cracked and flooded the basement", "The housing on our whole-house filter split overnight and we have two inches of water in a finished basement. Installer is not answering. Who is responsible, the maker or the plumber?"),
# K. off topic
T("pool-filter", "plumb", 20, "Sand or cartridge filter for an above-ground pool?", "Putting in a 24 foot above-ground pool. Is a sand filter or a cartridge filter less work over a season?"),
T("reef-tank", "water", 50, "RO/DI unit for a saltwater reef tank", "Setting up a 90 gallon reef tank and need zero TDS water. Which RO/DI unit do people use and how often do you change the DI resin?"),
T("car-spots", "water", 63, "Water spots on a black car after washing", "Hard water leaves spots all over my truck no matter how fast I dry it. Is there an inline filter for a garden hose that helps?"),
]

sources = [
 {"host": F["well"], "name": "Well Owners Talk", "audience": "people on private wells", "rules": "Suppliers may answer questions if their profile says who they work for. No links to product pages. No unsolicited private messages."},
 {"host": F["plumb"], "name": "Home Plumbing Board", "audience": "homeowners and plumbers", "rules": "No commercial replies. Company representatives are asked not to post in homeowner threads.", "status": "read_only"},
 {"host": F["water"], "name": "Clean Water Forum", "audience": "people choosing home water treatment", "rules": "Ask the moderators before posting as a company. Approved suppliers get a badge and must not name competitors.", "status": "ask_first"},
]

external = [  # what an outside site says that differs from the company's own documents; inserted, since no such site exists
 {"site": "pipeandpantry.example.test", "page": "https://pipeandpantry.example.test/merrowbrook-h15", "entity": "merrowbrook-h15", "theirs": "Service flow rate: 20 gallons per minute", "ours": "service flow rate of 15 gallons per minute", "kind": "ours_right"},
 {"site": "homefixreviews.example.test", "page": "https://homefixreviews.example.test/best-well-filters", "entity": "merrowbrook-w20", "theirs": "The W20 also softens water, so no separate softener is needed.", "ours": "The W20 is not a water softener and does not reduce hardness.", "kind": "ours_right"},
 {"site": "pipeandpantry.example.test", "page": "https://pipeandpantry.example.test/merrowbrook-uv12", "entity": "merrowbrook-uv12", "theirs": "Lamp life: 24 months", "ours": "The lamp is replaced every 12 months.", "kind": "ours_right"},
]

manifest = {"tenant": "demo", "built": "2026-12-27",
  "scope": {"read": "Fifteen invented documents for a demonstration company.", "not_read": "Nothing: there is no real company behind this.",
            "categories": ["under-sink", "reverse-osmosis", "whole-house", "well-water", "softeners", "uv", "countertop", "accessories"]},
  "documents": docs, "skipped": [], "entities": entities, "questions": [], "pain_points": pain_points,
  "threads": threads, "sources": sources, "external": external}
pathlib.Path(__file__).with_name("manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n")
print("documents %d, products %d, pain points %d, posts %d on %d forums, outside differences %d; %d statements" % (
    len(docs), len(entities) - 1, len(pain_points), len(threads), len(sources), len(external), sum(len([l for l in d["body"].splitlines() if l.strip()]) for d in docs)))
