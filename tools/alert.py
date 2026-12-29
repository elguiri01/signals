"""A message to the operator's phone, by Telegram. Brought in from the portfolio's notify.py on 29 December 2026.
The bot's details are read at the moment of sending, never at import, and never printed. Sending never raises:
a job must not fail because an alert about it could not go out."""
import json
from datetime import datetime

CONFIG = "/home/adrian/orchestrator/config/telegram.json"
LIMIT = 3800
ICONS = {"info": "\u2139\ufe0f", "success": "\u2705", "warning": "\u26a0\ufe0f", "error": "\u274c", "daily": "\U0001f4ca"}


def _chunks(text):
    if len(text) <= LIMIT:
        return [text]
    out, cur = [], ""
    for line in text.split("\n"):
        while len(line) > LIMIT:
            if cur:
                out.append(cur); cur = ""
            out.append(line[:LIMIT]); line = line[LIMIT:]
        if cur and len(cur) + 1 + len(line) > LIMIT:
            out.append(cur); cur = line
        else:
            cur = line if not cur else cur + "\n" + line
    return out + ([cur] if cur else [])


def send(message, level="info"):
    import requests
    try:
        with open(CONFIG) as f:
            cfg = json.load(f)
        url, worst = "https://api.telegram.org/bot%s/sendMessage" % cfg["token"], 200
        parts = _chunks(message)
        for i, p in enumerate(parts, 1):
            text = "%s [%s] %s" % (ICONS.get(level, ICONS["info"]), datetime.now().strftime("%H:%M"), p if len(parts) == 1 else "(%d/%d) %s" % (i, len(parts), p))
            r = requests.post(url, json={"chat_id": cfg["chat_id"], "text": text, "parse_mode": "Markdown"}, timeout=10)
            if r.status_code != 200:                      # Markdown it could not parse: send it plain
                r = requests.post(url, json={"chat_id": cfg["chat_id"], "text": text}, timeout=10)
            if r.status_code != 200:
                print("the alert was refused: %d" % r.status_code); worst = r.status_code
        return worst
    except Exception as e:
        print("the alert could not be sent: %s" % type(e).__name__)
        return None
