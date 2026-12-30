#!/usr/bin/env python3
"""sources.py -- a company's sources as the dashboard's Sources page sets them.

    python3 tools/sources.py show COMPANY                 settings and reading status
    python3 tools/sources.py website COMPANY DOMAIN       create the website source if the company has none
    python3 tools/sources.py scan COMPANY OUT.json [--max N]   read the website as its settings say (calls scan.py)

scan records when it ran and what went wrong on the source, so the page can show it.
"""
import json, pathlib, re, subprocess, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import db


def tenant(c, slug):
    r = c.execute("select id, name from tenant where slug=%s", (slug,)).fetchone()
    if not r:
        sys.exit(f"no company with slug {slug}")
    return r


def main():
    cmd, slug = sys.argv[1], sys.argv[2]
    c = db.connect(); tid, name = tenant(c, slug)
    web = c.execute("select id, config from source where tenant_id=%s and kind='website'", (tid,)).fetchone()
    if cmd == "show":
        for k, cfg, ran in c.execute("select kind, config, last_run_at from source where tenant_id=%s order by created_at", (tid,)):
            print(f"{k}: {json.dumps(cfg)} last run {ran}")
        for r in c.execute("select * from source_status(%s)", (tid,)):
            print(f"  {r[0]}: {r[1]} documents, {r[2]} analysed, {r[3]} facts, last read {r[4]:%Y-%m-%d}")
    elif cmd == "website":
        if web:
            sys.exit("this company already has a website source; change it on the Sources page")
        d = re.sub(r"^https?://|^www\.|/.*$", "", sys.argv[3].lower())
        c.execute("insert into source (tenant_id, kind, config) values (%s,'website',%s)",
                  (tid, json.dumps({"domain": d, "respect_robots": True, "include_subdomains": False, "extra_domains": []})))
        c.commit(); print(f"SOURCES SUMMARY: website {d} set for {name}")
    elif cmd == "scan":
        if not web:
            sys.exit("no website source set")
        cfg = web[1]
        args = [sys.executable, str(pathlib.Path(__file__).parent / "scan.py"), "https://www." + cfg["domain"] if cfg.get("www", True) else "https://" + cfg["domain"], sys.argv[3]]
        if not cfg.get("respect_robots", True):
            args.append("--ignore-robots")
        if cfg.get("include_subdomains"):
            args.append("--subdomains")
        if cfg.get("extra_domains"):
            args += ["--also", ",".join(cfg["extra_domains"])]
        if "--max" in sys.argv:
            args += ["--max", sys.argv[sys.argv.index("--max") + 1]]
        if "--pick" in sys.argv:
            args.append("--pick")
        r = subprocess.run(args, capture_output=True, text=True)
        print(r.stdout, end=""); print(r.stderr, end="", file=sys.stderr)
        problems = [l.strip()[9:] for l in r.stdout.splitlines() if l.strip().startswith("problem:")]
        if r.returncode:
            problems.insert(0, "the scan did not finish")
        c.execute("update source set last_run_at=now(), last_problems=%s where id=%s", (json.dumps(problems[:20]), web[0])); c.commit()
        sys.exit(r.returncode)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main() if len(sys.argv) > 2 else sys.exit(__doc__)
