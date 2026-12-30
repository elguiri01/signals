#!/usr/bin/env python3
"""copy_fill.py -- get the strings the homepage needs that homepage-copy-draft.json does not have.

    python3 site/copy_fill.py            say which strings are missing; ask nobody, write nothing
    python3 site/copy_fill.py --confirm  ask DeepSeek for the missing ones, check them, add them to the file

Every sentence is DeepSeek's, written from the fact fragments below with the humanizer's rules in front of it.
Nothing here is worded by the person or agent running it. A string that fails a check is not written.
Three kinds of string are added, each listed in the file so the page's test can tell them apart:
  _added_by_deepseek   written by DeepSeek here
  _from_brief          given word for word in Adrian's brief of 30 December 2026
  _carried_over        on the live page today, copied from build.py unchanged (the early-access form)"""
import json, pathlib, re, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "tools"))
COPY = HERE / "homepage-copy-draft.json"
DEMO = HERE.parent / "fixture" / "demo" / "manifest.json"
HUMANIZER = pathlib.Path.home() / "orchestrator" / "vendor" / "humanizer" / "SKILL.md"
BANNED = ["publish widely", "distribute", "knowledge base", "source of truth", "signals", "\u2014", "\u2013", "*"]

# What each string is for, and the facts it may use. These are instructions and fragments, not copy.
WANTED = {
 "cta_body_with_sequence": "Two or three short sentences for the early-access section of the VeroContext homepage. Facts: VeroContext is in early access. It is not open for sign-up yet. A person leaves a work email. We then send a few emails about how VeroContext works, and news of when it opens. Every email has an unsubscribe link. No account, no commitment. Do NOT say 'one note', 'one email' or 'a single'.",
 "hero_note_with_sequence": "One line of three very short phrases for under the hero button, for when leaving an email starts a short series of emails. Facts: VeroContext is in early access; a few emails about how it works and when it opens; no account. Do NOT say 'one note', 'one email' or 'a single'.",
 "hero_visual_label": "A screen-reader label, six to ten words, no full stop, for a diagram: the company's checked record in the middle, joined to three things that stand on it: pages, conversations, and answers from AI assistants.",
 "demo_marker": "A label of two to four words that tells the reader the panel shows an invented example, not a real company.",
 "demo_marker_note": "One short sentence: the company, the forum and the people in this panel are invented, to show what the product looks like.",
 "demo_tabs_label": "A screen-reader label, two to four words, for three tabs that show parts of the product.",
 "demo_record_heading": "A heading of two to four words for a screen that shows one fact from a company's checked record.",
 "demo_fact_label": "A label of one to three words meaning: this is a fact in the record.",
 "demo_source_label": "A label of two words meaning: the page this fact came from.",
 "demo_contradiction_label": "A label of two to three words meaning: a contradiction has been flagged.",
 "demo_contradiction_note": "One sentence, no figures, no product name: two of the company's own documents disagree here, and it is left for a person at the company to decide which is true.",
 "demo_conversations_heading": "A heading of two to four words for a screen that shows one forum thread found for the company.",
 "demo_problem_label": "A label of two to three words meaning: the problem we picked out of this thread.",
 "demo_person": "An invented first name and surname for an employee of an invented American water-filter company. Just the name.",
 "demo_draft_label": "A label of five to eight words that says this is a draft reply and that NAME is the person to post it. Write the word NAME where the person's name goes. The software never posts.",
 "demo_reply": "A forum reply of three sentences from a company employee to this post: 'We moved onto a well in March and everything white is turning orange. The test says iron 4 ppm and pH 7.1. Softener salesman says a softener will fix it, plumber says it will ruin the softener. Who is right?' Start with exactly: I work for Merrowbrook Water. Then answer from these facts only: the company's softeners remove clear-water iron up to 2 parts per million; the company's well water system removes iron up to 10 parts per million; it uses air injection and no chemicals or salt; it works on water with a pH between 6.8 and 8.5; it is not a water softener and does not reduce hardness. Name no product. No web address. Use no figure that is not in those facts or in the post.",
 "demo_answers_heading": "A heading of two to four words for a screen that shows what AI assistants answered to one question.",
 "demo_question": "One question a buyer on a private well would ask an AI assistant, about whether the Merrowbrook RO5 makes well water safe from bacteria. Name the Merrowbrook RO5. No figures.",
 "demo_record_says_label": "A label of two to three words meaning: what the company's record says.",
 "demo_assistants": "Three neutral labels for three unnamed AI assistants, in a JSON array of three strings. No real product or company names. Use letters, not numbers.",
 "demo_wrong_answer": "One short sentence, as an AI assistant would wrongly say it: that the Merrowbrook RO5 also disinfects the water, so no separate disinfection is needed on a well. No figures.",
 "demo_right_answer": "One short sentence, as an AI assistant would correctly say it, from this fact: the RO5 is for water that is already safe from bacteria; on a private well, disinfect the water first. No figures.",
}
FROM_BRIEF = {"demo_tabs": ["Record", "Conversations", "Answers"],
              "proof_tiles": [{"n": "19", "label": "wrong"}, {"n": "9", "label": "no answer"}, {"n": "92", "label": "right"}, {"n": "0 of 30", "label": "named"}],
              "proof_caption": "One manufacturer, first day"}
CARRIED = {"form": {"placeholder": "you@yourcompany.com", "submit_label": "Join the early access list", "home_label": "VeroContext home", "nav_label": "Main navigation",
                    "done_title": "You\u2019re on the list.", "done_before": "We\u2019ll send one note to ", "done_after": " when early access opens.",
                    "failed": "That did not go through. Please check the address and try again.",
                    "accept_before": "I accept the ", "accept_terms": "terms", "accept_between": " and the ", "accept_privacy": "privacy policy", "accept_after": ".",
                    "receive": "You will receive a few emails about how VeroContext works and news of when it opens. Every email has an unsubscribe link. No account or commitment required.",
                    "tick": "Please tick the box to accept the terms and the privacy policy.",
                    "sent_before": "We have sent an email to ", "sent_after": ". Open it and confirm your address to hear from us."}}

SYSTEM = """You write short strings for the homepage of VeroContext, a product that builds one checked record of what is true about a company and its products. Plain English, sentence case, the way a careful person writes. No exclamation marks, no em dashes, no en dashes, no asterisks, no sales language.
Never use these words or phrases: publish widely, distribute, knowledge base, source of truth, signals.
Use only the facts given for each string. Add no fact, figure, name or claim that is not given.
Before you answer, check each string against the writing rules that follow and rewrite any that break them.

WRITING RULES
"""


def bad(key, v, demo_text):
    s = json.dumps(v) if not isinstance(v, str) else v
    low = s.lower()
    for b in BANNED:
        if b in low:
            return "it contains %r" % b
    if key in ("cta_body_with_sequence", "hero_note_with_sequence") and re.search(r"one note|one email|a single", low):
        return "it promises one note"
    if key == "demo_draft_label" and "NAME" not in s:
        return "it has no NAME"
    if key == "demo_reply" and not s.startswith("I work for Merrowbrook Water."):
        return "it does not open with who is writing"
    if key == "demo_assistants" and (not isinstance(v, list) or len(v) != 3 or re.search(r"\d|chatgpt|gemini|perplexity|claude|copilot|google|openai", low)):
        return "it is not three neutral labels"
    for num in re.findall(r"\d+(?:\.\d+)?", s):
        ok_in = demo_text + " 4 7.1" if key == "demo_reply" else "RO5" if key in ("demo_question", "demo_wrong_answer", "demo_right_answer") else ""   # a product's name carries its own figure
        if num not in ok_in:
            return "it carries the figure %s, which its facts do not give" % num
    return None


def main():
    copy = json.loads(COPY.read_text()); demo_text = DEMO.read_text()
    missing = [k for k in WANTED if k not in copy]
    plain = [k for k in list(FROM_BRIEF) + list(CARRIED) if k not in copy]
    print("missing, to ask DeepSeek for: %s" % (", ".join(missing) or "none")); print("missing, from the brief or the live page: %s" % (", ".join(plain) or "none"))
    if "--confirm" not in sys.argv:
        print("COPY FILL SUMMARY: dry run, nothing asked, nothing written"); return
    spent, refused = 0.0, {}
    if missing:
        import providers
        prompt = "Write these strings. Reply with one JSON object and nothing else, with exactly these keys.\n\n" + "\n\n".join("%s: %s" % (k, WANTED[k]) for k in missing)
        txt, spent = providers.write(prompt, system=SYSTEM + (HUMANIZER.read_text() if HUMANIZER.exists() else ""), max_tokens=1800)
        a = txt.find("{"); got = json.JSONDecoder().raw_decode(txt, a)[0] if a >= 0 else {}
        for k in missing:
            v = got.get(k)
            v = v.strip() if isinstance(v, str) else v
            why = "DeepSeek gave nothing" if not v else bad(k, v, demo_text)
            if why:
                refused[k] = why; continue
            copy[k] = v; copy.setdefault("_added_by_deepseek", []).append(k)
        try:
            import db
            c = db.connect(); c.execute("insert into spend (tenant_id, step, provider, what, units, usd) values (null, 'site.copy', 'deepseek', 'homepage strings', 1, %s)", (round(spent, 5),)); c.commit()
        except Exception as e:
            print("the cost could not be recorded: %s" % str(e)[:80])
    for src, name in ((FROM_BRIEF, "_from_brief"), (CARRIED, "_carried_over")):
        for k, v in src.items():
            if k not in copy:
                copy[k] = v; copy.setdefault(name, []).append(k)
    COPY.write_text(json.dumps(copy, indent=1, ensure_ascii=False) + "\n")
    for k, why in refused.items():
        print("  NOT written: %s, because %s" % (k, why))
    print("COPY FILL SUMMARY: %d from DeepSeek, %d refused, $%.4f spent; file written" % (len(missing) - len(refused), len(refused), spent))


if __name__ == "__main__":
    main()
