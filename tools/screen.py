#!/usr/bin/env python3
"""screen.py -- the check a private document passes before any of it reaches a language model (SPEC, "Documents we
should not touch", rules 2 and 3). Runs on our own machine, on the name first and then the text. Returns a reason to
hold the file, or None. It is deliberately quick to hold: the company's admin can release a file with one click,
and a held brochure costs a click where a read payroll file costs trust.
"""
import re

NAME = [
    (r"invoice|payslip|pay[ _-]?roll|salar(y|ies)|bank|statement[ _-]?of[ _-]?account|budget|p60|p45|tax|vat[ _-]?return|management[ _-]?accounts|balance[ _-]?sheet|p&l|profit|forecast|price[ _-]?model|costing|margin", "its name suggests financial information"),
    (r"customer[ _-]?list|client[ _-]?list|patient|crm|orders?[ _-]?export|complaint|quote[ _-]?for|quotation", "its name suggests information about customers"),
    (r"\bcv\b|resume|appraisal|disciplinary|grievance|rota|sickness|absence|\bhr\b|personnel", "its name suggests information about staff"),
    (r"contract|\bnda\b|agreement|minutes|board|dispute|litigation|acquisition|strategy", "its name suggests a legal or board document"),
    (r"password|credential|secret|\bkeys?\b|certificate|\.pem$|\.pfx$", "its name suggests passwords or keys"),
]


def luhn(d):
    s, alt = 0, False
    for ch in reversed(d):
        n = int(ch)
        if alt:
            n = n * 2 - 9 if n > 4 else n * 2
        s += n; alt = not alt
    return s % 10 == 0


def by_name(name):
    n = name.lower()
    for pat, why in NAME:
        if re.search(pat, n):
            return why
    return None


def by_text(text):
    t = text[:2_000_000]; low = t.lower()
    if re.search(r"\b[A-Z]{2}\d{2}[ ]?(?:[A-Z0-9]{4}[ ]?){3,7}[A-Z0-9]{1,4}\b", t) and re.search(r"iban", low):
        return "it contains bank account details"
    if len(re.findall(r"\b\d{2}[- ]\d{2}[- ]\d{2}\b[^\n]{0,40}\b\d{8}\b", t)) >= 1 and re.search(r"sort code|account n", low):
        return "it contains bank account details"
    if any(luhn(re.sub(r"\D", "", m)) for m in re.findall(r"\b(?:\d[ -]?){15,16}\b", t)) and re.search(r"card|visa|mastercard|expiry|cvv", low):
        return "it contains what looks like a payment card number"
    if re.search(r"\b(?!BG|GB|NK|KN|TN|NT|ZZ)[A-CEGHJ-PR-TW-Z][A-CEGHJ-NPR-TW-Z] ?\d{2} ?\d{2} ?\d{2} ?[A-D]\b", t) and re.search(r"national insurance|ni n(o|umber)", low):
        return "it contains a National Insurance number"
    if re.search(r"private (and|&) confidential|strictly confidential|without prejudice|commercial in confidence|not for distribution", low[:6000]):
        return "it is marked confidential"
    if len(re.findall(r"gross pay|net pay|basic salary|annual salary|salary of £|payslip|tax code", low)) >= 2:
        return "it contains salary information"
    if re.search(r"nhs (no|number)|date of birth|\bd\.?o\.?b\b|patient name|next of kin", low) and len(re.findall(r"date of birth|\bd\.?o\.?b\b|nhs (no|number)|patient name", low)) >= 2:
        return "it contains personal or medical details of named people"
    emails = {e.lower() for e in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", t)}
    if len({e.split("@")[1] for e in emails}) >= 12 or len(emails) >= 25:
        return "it contains a list of people's contact details"
    if len(re.findall(r"invoice (no|number|date)|amount due|payment terms|remittance", low)) >= 3:
        return "it looks like an invoice or statement"
    return None
