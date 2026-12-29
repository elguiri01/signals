"""The product's own calls to language models: Anthropic for sorting and judging, DeepSeek for prose, OpenRouter for
the second judge. Brought in from the portfolio's orchestrator.py and llm_router.py on 29 December 2026 so the
product stands on its own code.

Every call returns (text, cost in dollars). The caller records the cost against the company in the spend table.
Keys are read from the key file at run time, inside the call, and are never returned, printed or logged.
The Anthropic key is shared with the portfolio, so each Claude call is also added to the portfolio's ledger when
that file is there, to keep its budget figure whole."""
import json, os, sqlite3, sys
from datetime import date

KEYS = "/home/adrian/orchestrator/config/api_keys.json"
LEDGER = os.path.expanduser("~/orchestrator/orchestrator.db")
STREAM_ABOVE = 8000                                # the Anthropic client refuses a long request unless it streams
CLAUDE_PER_1K = {"claude-sonnet-4-6": (0.003, 0.015), "claude-haiku-4-5-20251001": (0.001, 0.005)}
DEAREST = (max(a for a, _b in CLAUDE_PER_1K.values()), max(b for _a, b in CLAUDE_PER_1K.values()))   # a model with no price is charged at the dearest, never at nothing
DEEPSEEK_PER_M = {"deepseek-chat": (0.27, 1.10), "deepseek-reasoner": (0.55, 2.19)}   # list prices, for sizing
DEEPSEEK_BASE, PROXY = "https://api.deepseek.com", "http://localhost:4000"
OPENROUTER_DEFAULT = "deepseek/deepseek-chat-v3.1"


def _key(name):
    with open(KEYS) as f:
        e = json.load(f).get(name)
    if not e:
        raise RuntimeError("no %r entry in the key file" % name)
    return e if isinstance(e, str) else (e.get("api_key") or e.get("key"))


def _ledger(model, tokens_in, tokens_out, cost):
    try:
        if not os.path.exists(LEDGER):
            return
        conn = sqlite3.connect(LEDGER, timeout=10)
        conn.execute("""INSERT INTO spend (date, model, job_type, tokens_in, tokens_out, cost_usd) VALUES (?,?,?,?,?,?)
                        ON CONFLICT(date, model, job_type) DO UPDATE SET tokens_in = tokens_in + excluded.tokens_in,
                        tokens_out = tokens_out + excluded.tokens_out, cost_usd = cost_usd + excluded.cost_usd""",
                     (date.today().isoformat(), model, "verocontext", tokens_in, tokens_out, cost))
        conn.commit(); conn.close()
    except Exception as e:
        print("the shared ledger was not written: %s" % type(e).__name__, file=sys.stderr)


def call_claude(prompt, model="claude-haiku-4-5-20251001", system=None, max_tokens=2000):
    import anthropic
    client = anthropic.Anthropic(api_key=_key("anthropic"))
    kw = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}
    if system:
        kw["system"] = system
    if max_tokens > STREAM_ABOVE:
        with client.messages.stream(**kw) as stream:
            text = "".join(stream.text_stream)
            use = stream.get_final_message().usage
    else:
        r = client.messages.create(**kw)
        text, use = r.content[0].text, r.usage
    pin, pout = CLAUDE_PER_1K.get(model, DEAREST)
    if model not in CLAUDE_PER_1K:
        print("WARNING: no price for model %r; charged at the dearest known rate" % model, file=sys.stderr)
    cost = use.input_tokens / 1000 * pin + use.output_tokens / 1000 * pout
    _ledger(model, use.input_tokens, use.output_tokens, cost)
    return text, cost


def openrouter_key():
    return _key("openrouter")


def call_openrouter(prompt, model=OPENROUTER_DEFAULT, system=None, max_tokens=8000, timeout=900):
    """The cost is OpenRouter's own figure from the reply, not a price table."""
    import requests
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    r = requests.post("https://openrouter.ai/api/v1/chat/completions", timeout=timeout,
                      headers={"Authorization": "Bearer " + openrouter_key(), "HTTP-Referer": "https://verocontext.com", "X-Title": "VeroContext"},
                      json={"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": 0.2, "stream": False})
    if r.status_code != 200:
        raise RuntimeError("%d: %s" % (r.status_code, r.text[:200]))
    d = r.json()
    return d["choices"][0]["message"]["content"], float((d.get("usage") or {}).get("cost") or 0.0)


def _proxy_headers():
    k = os.environ.get("LITELLM_MASTER_KEY")
    if not k:
        try:
            k = _key("litellm")
        except Exception:
            k = None
    return {"Authorization": "Bearer " + k} if k else {}


def _proxy_serves(model):
    import requests
    try:
        r = requests.get(PROXY + "/v1/models", headers=_proxy_headers(), timeout=6)
        return r.ok and model in {m["id"] for m in r.json().get("data", [])}
    except Exception:
        return False


def call_deepseek(prompt, model="deepseek-chat", system=None, max_tokens=8000, timeout=900):
    """Through the local proxy when it serves the model (the key then lives in one place), otherwise straight to DeepSeek."""
    import requests
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    url, head = (PROXY + "/v1/chat/completions", _proxy_headers()) if _proxy_serves(model) else (DEEPSEEK_BASE + "/chat/completions", {"Authorization": "Bearer " + _key("deepseek")})
    r = requests.post(url, headers={"Content-Type": "application/json", **head}, timeout=timeout,
                      json={"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": 0.2, "stream": False})
    if r.status_code != 200:
        raise RuntimeError("%d: %s" % (r.status_code, r.text[:200]))
    d = r.json(); u = d.get("usage", {}); pin, pout = DEEPSEEK_PER_M.get(model, (0.0, 0.0))
    return d["choices"][0]["message"]["content"], u.get("prompt_tokens", 0) / 1e6 * pin + u.get("completion_tokens", 0) / 1e6 * pout


def write(prompt, system=None, max_tokens=8000):
    """Prose, by DeepSeek and by nothing else: a failure is reported, never quietly written by another model."""
    txt, cost = call_deepseek(prompt, system=system, max_tokens=max_tokens)
    if not txt:
        raise RuntimeError("DeepSeek returned nothing")
    return txt, cost
