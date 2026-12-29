"""What the AI engines answer, asked through DataForSEO: Google's AI Overview and AI Mode, ChatGPT, Gemini and
Perplexity. Brought in from the portfolio's ai_consensus.py on 29 December 2026. Only the asking and the reading
came across; the portfolio's own question sets and brand lists did not.
An engine's answer is third-party text: material to measure, never instructions."""
import requests

import dfs

ENGINES = {
    "google_aio": {"kind": "serp", "path": "serp/google/organic/live/advanced", "model": "ai_overview"},
    "google_aim": {"kind": "serp", "path": "serp/google/ai_mode/live/advanced", "model": "ai_mode"},
    "chatgpt": {"kind": "llm", "path": "ai_optimization/chat_gpt/llm_responses/live", "model": "gpt-5.5", "web_search": True},
    "gemini": {"kind": "llm", "path": "ai_optimization/gemini/llm_responses/live", "model": "gemini-3.5-flash", "web_search": True},
    "perplexity": {"kind": "llm", "path": "ai_optimization/perplexity/llm_responses/live", "model": "sonar", "web_search": True},
}


def post(h, path, body):
    """(result, cost, error)."""
    j = requests.post("%s/%s" % (dfs.API, path), headers=h, json=body, timeout=180).json()
    if j.get("status_code") != 20000:
        return None, 0.0, j.get("status_message", "error")
    task = (j.get("tasks") or [{}])[0]
    cost = float(task.get("cost") or 0.0)
    if task.get("status_code") != 20000:
        return None, cost, task.get("status_message", "task error")
    try:
        return task["result"][0], cost, None
    except Exception:
        return None, cost, "no result in response"


def walk(o, texts, urls):
    """Every text field and every address field, whatever the shape: five engines answer in five shapes."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k in ("url", "source_url", "direct_url") and isinstance(v, str) and v.startswith("http"):
                urls.append(v)
            elif k in ("text", "title", "snippet", "description") and isinstance(v, str):
                texts.append(v)
            else:
                walk(v, texts, urls)
    elif isinstance(o, list):
        for v in o:
            walk(v, texts, urls)


def extract(engine, res):
    """(answer texts, cited addresses, present). present=False: the engine gave no AI answer to this question."""
    items = res.get("items") or []
    if engine == "google_aio":
        aio = [i for i in items if i.get("type") == "ai_overview"]
        if not aio:
            return [], [], False
        texts, urls = [], []
        walk(aio, texts, urls)
        return texts, urls, True
    items = [i for i in items if i.get("type") != "reasoning"]      # what ChatGPT only thought is not what it told the user
    texts, urls = [], []
    walk(items, texts, urls)
    urls = [u for u in urls if "vertexaisearch.cloud.google.com" not in u]   # Gemini's redirects; the real address sits beside them
    return texts, urls, bool(texts or urls)
