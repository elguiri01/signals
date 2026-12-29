"""The product's own page reader for other people's public pages (forum conversations, forum feeds, forum rules).
It says who it is, reads a site's robots file first, and never tries to get round a refusal.
Brought in from the portfolio's sitemap_source.py on 29 December 2026 so the product stands on its own code."""
import gzip
import signal
import urllib.error
import urllib.request
import urllib.robotparser
from urllib.parse import urlparse

UA = "VeroContextBot/0.1 (+https://verocontext.com; reads public forum conversations so a company can answer in person)"
_RP = {}


class _Timeout(Exception):
    pass


def _alarm(*a):
    raise _Timeout()


def get(u, maxb=6_000_000, t=20):
    """The page as text. Raises on any refusal: the caller records it, nothing here retries or disguises itself."""
    old = signal.signal(signal.SIGALRM, _alarm)
    signal.alarm(t + 5)
    try:
        req = urllib.request.Request(u, headers={"User-Agent": UA})
        b = urllib.request.urlopen(req, timeout=t).read(maxb)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    return b.decode("utf8", "ignore")


def allowed(u):
    """May we fetch this address? A robots file that is absent allows everything. One we are refused, or cannot
    reach, allows nothing, because we do not know the rules."""
    p = urlparse(u)
    base = "%s://%s" % (p.scheme, p.netloc)
    if base not in _RP:
        rp = urllib.robotparser.RobotFileParser()
        try:
            rp.parse(get(base + "/robots.txt", 300_000, 12).splitlines())
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                rp.parse([])
            else:
                rp = None
        except Exception:
            rp = None
        _RP[base] = rp
    rp = _RP[base]
    return False if rp is None else rp.can_fetch(UA, u)
