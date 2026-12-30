#!/usr/bin/env python3
"""The early-access emails are sent by a job kind, system.signup, queued every ten minutes and only while the
sequence is switched on. Idempotent, anchor-checked."""
import pathlib, sys
P = pathlib.Path(__file__).resolve().parents[1] / "jobs.py"; s = P.read_text()
if "system.signup" in s:
    sys.exit("already applied")
E = [('''    HANDLERS["system.billing"] = billing.reread_job\n''', '''    HANDLERS["system.billing"] = billing.reread_job
    import signup
    HANDLERS["system.signup"] = signup.job\n'''),
     ('''    if now.hour == 3 and not c.execute("select 1 from job where kind='system.billing\'''', '''    if c.execute("select early_access_sequence from signup_settings").fetchone()[0] and not c.execute("select 1 from job where kind='system.signup' and (state in ('queued','running') or created_at > now() - interval '10 minutes')").fetchone():
        enqueue(c, None, "system.signup", max_attempts=1); n += 1                # the early-access emails; never queued while the switch is off
    if now.hour == 3 and not c.execute("select 1 from job where kind='system.billing\'''')]
for a, b in E:
    if s.count(a) != 1:
        sys.exit("anchor found %d times, nothing written" % s.count(a))
    s = s.replace(a, b)
P.write_text(s); print("applied")
