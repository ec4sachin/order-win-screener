"""Telegram alerts for high-value order wins.

After each scan, sends one message per NEW order whose value is at least ALERT_MIN_PCT of the
company's TTM revenue. Every order is sent only once (tracked in data/telegram_sent.json).

Needs one GitHub secret: TELEGRAM_BOT_TOKEN (from @BotFather).
Your chat is found automatically after you send /start to the bot (saved in data/telegram_chat.json).
Optional secret TELEGRAM_CHAT_ID overrides that (e.g. to post into a group or channel).

  python -m screener.telegram          # send alerts for new high orders
  python -m screener.telegram --test   # send a test message
"""
import argparse
import hashlib
import html
import json
import os
import sys
from datetime import datetime, timedelta

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_JSON = os.path.join(ROOT, "docs", "data.json")
SENT_JSON = os.path.join(ROOT, "data", "telegram_sent.json")
CHAT_JSON = os.path.join(ROOT, "data", "telegram_chat.json")

ALERT_MIN_PCT = 20        # alert when order ≥ 20% of TTM revenue
MAX_AGE_DAYS = 10         # only alert on orders announced in the last 10 days
MAX_MESSAGES = 25         # per run; anything beyond is summarised in one message

API = "https://api.telegram.org/bot{token}/{method}"


def dashboard_url():
    repo = os.environ.get("GITHUB_REPOSITORY", "ec4sachin/order-win-screener")
    owner, name = repo.split("/", 1)
    return f"https://{owner.lower()}.github.io/{name}/"


def call(token, method, **params):
    r = requests.post(API.format(token=token, method=method), json=params, timeout=30)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {data.get('description')}")
    return data["result"]


def find_chat_id(token):
    """Explicit secret → saved chat → the latest chat that messaged the bot."""
    env = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if env:
        return env
    if os.path.exists(CHAT_JSON):
        saved = json.load(open(CHAT_JSON)).get("chat_id")
        if saved:
            return saved
    updates = call(token, "getUpdates", limit=100)
    for u in reversed(updates):
        msg = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
        chat = msg.get("chat")
        if chat:
            json.dump({"chat_id": chat["id"]}, open(CHAT_JSON, "w"))
            return chat["id"]
    return None


def order_id(o):
    raw = f"{o['key']}|{o['date']}|{o.get('value_cr')}|{o.get('headline', '')[:80]}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]


def cr(v):
    if v is None:
        return "—"
    return f"₹{v:,.0f} Cr" if v >= 100 else f"₹{v:,.2f} Cr".replace(".00 Cr", " Cr")


def message(o, c, base):
    e = html.escape
    sym = c.get("nse") or c.get("bse") or ""
    pct = o["pct_rev"]
    level = "🔥 BIG ORDER" if pct >= 25 else "🔔 HIGH ORDER"
    lines = [
        f"<b>{level}</b>",
        f"<b>{e(c['name'])}</b>" + (f"  ({e(str(sym))})" if sym else ""),
        f"Order: <b>{cr(o['value_cr'])}</b> = <b>{pct:.1f}%</b> of TTM revenue",
        f"Revenue {cr(c.get('rev_ttm_cr'))} · MCap {cr(c.get('mcap_cr'))}",
        (f"Unexecuted order book ≈ <b>{cr(c.get('pend_cr'))}</b> = {c['pend_pct']:.0f}% of revenue "
         f"({'reported' if c.get('pend_basis') == 'reported' else 'est.'})" if c.get("pend_pct") else None),
        f"Announced {datetime.strptime(o['date'], '%Y-%m-%d'):%d %b %Y} · {o['ex']}",
    ]
    if o.get("chk"):
        lines.append("⚠️ <b>CHECK</b>: very large vs company size — verify the value in the filing")
    head = o.get("headline", "").split(" | ", 1)[-1]
    if head:
        lines.append("")
        lines.append(e(head[:300]))
    links = []
    if o.get("pdf"):
        links.append(f'<a href="{e(o["pdf"])}">Filing</a>')
    links.append(f'<a href="{base}#c/{e(o["key"])}">Company page</a>')
    lines.append("")
    lines.append(" · ".join(links))
    return "\n".join(l for l in lines if l is not None)


def send(token, chat_id, text):
    call(token, "sendMessage", chat_id=chat_id, text=text, parse_mode="HTML",
         disable_web_page_preview=True)


def main(test=False):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("Telegram: no TELEGRAM_BOT_TOKEN secret set — skipping alerts")
        return
    chat_id = find_chat_id(token)
    if not chat_id:
        print("Telegram: no chat found. Open your bot in Telegram, send /start, then run again.")
        return
    base = dashboard_url()
    if test:
        send(token, chat_id, f"✅ Order Win Tracker test message.\nAlerts: new orders ≥ {ALERT_MIN_PCT}% of TTM revenue.\n{base}")
        print("Telegram: test message sent")
        return

    data = json.load(open(DATA_JSON))
    companies = {c["key"]: c for c in data["companies"]}
    cutoff = (datetime.now() - timedelta(days=MAX_AGE_DAYS)).strftime("%Y-%m-%d")
    high = [o for o in data["orders"]
            if o.get("pct_rev") is not None and o["pct_rev"] >= ALERT_MIN_PCT and o["date"] >= cutoff]

    first_run = not os.path.exists(SENT_JSON)
    sent = set() if first_run else set(json.load(open(SENT_JSON)))
    new = [o for o in high if order_id(o) not in sent]
    new.sort(key=lambda o: (o["date"], o["pct_rev"]))

    if first_run:
        # Don't flood you on day one: send a hello + the current list in one message, then only new ones.
        lines = [f"✅ <b>Order Win Tracker connected</b>",
                 f"You'll get a message for every new order ≥ {ALERT_MIN_PCT}% of TTM revenue "
                 f"(checked at 7 AM and 4 PM).", ""]
        if new:
            lines.append(f"Orders ≥ {ALERT_MIN_PCT}% from the last {MAX_AGE_DAYS} days:")
            for o in sorted(new, key=lambda o: -o["pct_rev"])[:30]:
                c = companies.get(o["key"], {})
                lines.append(f"• {html.escape(c.get('name', o['key']))} — {cr(o['value_cr'])} "
                             f"({o['pct_rev']:.0f}%){' ⚠️' if o.get('chk') else ''}")
        lines += ["", f'<a href="{base}">Open dashboard</a>']
        send(token, chat_id, "\n".join(lines))
    else:
        for o in new[:MAX_MESSAGES]:
            c = companies.get(o["key"], {"name": o["key"]})
            send(token, chat_id, message(o, c, base))
        if len(new) > MAX_MESSAGES:
            send(token, chat_id, f"…and {len(new) - MAX_MESSAGES} more high orders. "
                                 f'<a href="{base}#new">See all</a>')

    sent.update(order_id(o) for o in new)
    json.dump(sorted(sent), open(SENT_JSON, "w"))
    print(f"Telegram: {len(new)} high order(s) {'listed in welcome message' if first_run else 'sent'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="send a test message")
    a = ap.parse_args()
    try:
        main(a.test)
    except Exception as ex:      # an alert problem must never break the scan or the dashboard
        print(f"Telegram error: {ex}")
        sys.exit(0)
