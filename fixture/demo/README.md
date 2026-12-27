# The demonstration company

Merrowbrook Water: an invented US maker of home water filters, softeners and purifiers. For Loom videos and
marketing screens. Nothing in it is real: not the company, the products, the documents, the forums or the posts.
Written 27 December 2026 as content only. **Not loaded yet.** Loading it is a build job.

`make_manifest.py` holds the content and writes `manifest.json`, in the format of `fixture/manifest.json` with three
additions: each thread is an object with `host` and `days_ago`; `sources` (three invented forums with their posting
rules); `external` (three outside pages that differ from the company's documents, to be inserted, since no such
site exists to be found).

## What the build has to do

1. A company with slug `demo`, name "Merrowbrook Water", country US, `settings.demo = true`. Not `vc-test`: the
   nightly self-test clears that one.
2. One sign-in for recording, an admin of this company only, so the System page and other companies never show.
3. Run the real chain on the manifest: load, read, classify, contradictions, policy, second check, company reader,
   then the tracker steps on the inserted posts, heard problems, pages, match. Real output, so a video never
   shows the product doing something it cannot do. Expect $5 to $10, once.
4. Run Set-up through to accepted, so the Set-up page shows a finished state. Do not run the paid places step:
   insert `sources` instead.
5. Insert `external` as external sources and open external contradictions.
6. No schedules. It costs nothing between recordings.
7. `reset`: put the company back to the scripted state below in one command, so every recording starts the same.
8. Leave it out of every total on the System page, and out of the self-test's isolation list of "other companies"
   only if that list would otherwise fail.

## The scripted state: one short video each

| Moment | What is planted |
| --- | --- |
| A contradiction caught | RO5 membrane life: 24 months in the brochure, 36 in the manual. H10 cartridge: 100,000 gallons in the brochure, 80,000 in the manual. Leave both open. |
| A wrong figure on another site | `external`: a retailer gives the H15 as 20 gallons a minute (ours 15) and the UV12 lamp as 24 months (ours 12); a review site says the W20 softens water. |
| A customer problem no page answers | Five posts on a rotten-egg smell from hot taps only (keys `hot-only-smell` and four more). No document mentions water heaters or anode rods, so it should surface under Heard in conversations as a gap. |
| A fact corrected, its page follows | Approve the H10 page first. In the video, settle the H10 contradiction: the page is marked waiting, rebuilt, and the approved copy is unchanged. |
| A private file set aside | Upload a file named `Payroll_Q3_2026.xlsx` (any content). It should be set aside unread. |
| A reply that states something wrong | `merrowbrook-ro5-question`: the post repeats a reply saying the RO5 disinfects water. The brochure says it does not. |
| The brand named with our own contradiction | `merrowbrook-h10-capacity`: a customer has noticed the 100,000 against 80,000 figures. |
| Conversations for a person, not a company | `formula-nitrates`, `chemo-water`, `leak-damage` should be routed to a person and stay off the list. |
| Not ours | `pool-filter`, `reef-tank`, `car-spots` should be sorted as off topic. |
| Posting rules beside a conversation | Three forums: one allows suppliers who say who they are, one is read only, one is ask first. |
| On whose word | Record one confirmation by an agency person naming someone at the company. |

Check after loading that each moment actually appears. Where the product does not produce one (for example the
hot-water gap is not surfaced), that is a finding about the product: report it, do not fake the screen.

## Rules for using it

- Say "demonstration company" in every video description and on any page that shows these screens.
- Never quote its numbers as results. It shows what the screens do, not that a client gained anything.
- The About document states that Merrowbrook is a demonstration company created by VeroContext. Keep that line.
