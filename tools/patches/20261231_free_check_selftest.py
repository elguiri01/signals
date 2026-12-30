#!/usr/bin/env python3
"""Adds the free check to the self-test's sign-up group: the two test files that hold the brief's tests are run as
they stand (each works inside one rolled-back transaction, reads no website, sends no email and spends nothing).
Idempotent and anchor-checked."""
import pathlib, sys
p = pathlib.Path(__file__).resolve().parent.parent / "selftest.py"; s = p.read_text()
if "test_freecheck.py" in s:
    sys.exit("PATCH SUMMARY: already applied")
a = '''def signup_checks(ok):
    """The record of people and the early-access emails. No network, no email. Its own connection; everything is rolled back."""
    import signup
'''
b = a + '''    import subprocess
    for name, f in (("the sign-up page and paying first", "test_signup.py"), ("the free check: its limits, what the person can see, and subscribing", "test_freecheck.py")):
        r = subprocess.run([sys.executable, str(HERE / f)], capture_output=True, text=True, timeout=900)
        tail = ([l for l in (r.stdout or "").splitlines() if "SUMMARY" in l] or ["no summary"])[-1]
        bad = [l.strip() for l in (r.stdout or "").splitlines() if "FAIL" in l][:3]
        ok("sign-up", "%s (%s)" % (name, tail.replace("TEST SUMMARY: ", "")), r.returncode == 0, bad or (r.stderr or "")[-200:])
'''
if s.count(a) != 1:
    sys.exit("anchor not found exactly once, nothing written")
p.write_text(s.replace(a, b)); print("PATCH SUMMARY: selftest.py changed")
