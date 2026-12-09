"""Reads two things from filings that order values alone can't tell us:

1. The company's own reported ORDER BOOK (unexecuted orders), e.g.
   "The total accumulated order book including this contract is Rs. 4,029.05 Crores"
   "Order book stands at ₹12,345 crore as on 30th September 2026"
2. An order's EXECUTION PERIOD, e.g. "to be completed within 24 months", "over a period of 3 years".

Pure text logic, no network, so it can be tested offline.
"""
import html
import re
from datetime import datetime

import numpy as np
import pandas as pd

from screener import core

DEFAULT_EXEC_MONTHS = 24      # used when a filing doesn't state the execution period
OB_MAX_AGE_DAYS = 400         # a reported order book older than this is not used
OB_MAX_X_REVENUE = 15         # order book > 15× revenue is treated as a misread

# ── Order book ───────────────────────────────────────────────────────
_OB = r"(?:order\s*book(?:\s*position)?|order\s*backlog|unexecuted\s*orders?|outstanding\s*orders?|orders?\s*in\s*hand|pending\s*orders?)"
_AMT = core._CUR + r"?\s*(?P<num>" + core._NUM + r")\s*/?-?\s*" + core._UNIT
# "order book (of / stands at / is / at / to / ~) ₹X Cr" — amount within 90 chars after the phrase
OB_AFTER = re.compile(_OB + r"(?P<mid>[^.;|]{0,90}?)" + _AMT + r"\b", re.I)
# "₹X Cr order book" / "Rs. 194 Bn order book"
OB_BEFORE = re.compile(_AMT + r"\b(?P<mid>[^.;|]{0,25}?)" + _OB, re.I)

# The amount is not the order book itself
OB_NOT = re.compile(
    r"\b(by|with|added|addition|adds|inflow|inflows|target\w*|aim\w*|expect\w*|plan\w*|guidance|pipeline|bid\w*|"
    r"tender\w*|L-?1|potential|opportunit\w*|including|this order|this contract|new|fresh|win\w*|secur\w*|"
    r"receiv\w*|bag\w*|of which|segment|division|share)\b", re.I)
# words before the phrase that mean the amount is an increase or a goal, not the total
OB_NOT_BEFORE = re.compile(r"\b(by|boost\w*|add\w*|strengthen\w*|target\w*|towards|aim\w*|to build)\W*$", re.I)
# "total / accumulated / overall order book" is the total even when other words sit in between
OB_TOTAL = re.compile(r"\b(total|accumulated|overall|consolidated)\b", re.I)

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_PAT = re.compile(
    r"\b(?:as\s*(?:on|of|at)|ended|ending|till)\s*(?:the\s*)?"
    r"(?:(?P<d1>\d{1,2})(?:st|nd|rd|th)?\s*(?P<m1>[A-Za-z]{3,9})[,\s]*(?P<y1>20\d{2})"
    r"|(?P<m2>[A-Za-z]{3,9})\s*(?P<d2>\d{1,2})(?:st|nd|rd|th)?[,\s]*(?P<y2>20\d{2})"
    r"|(?P<d3>\d{1,2})[./-](?P<m3>\d{1,2})[./-](?P<y3>20\d{2}))", re.I)
QFY_PAT = re.compile(r"\b(?:Q(?P<q>[1-4])|H(?P<h>[12]))\s*(?:FY)?\s*'?(?P<fy>20\d{2}|\d{2})(?:\s*-\s*(?P<fy2>\d{2,4}))?\b", re.I)


def _date_from(text, default):
    """As-of date mentioned in text (e.g. 'as on 30th September 2026', 'Q2 FY27'), else default."""
    m = DATE_PAT.search(text)
    if m:
        try:
            if m.group("y1"):
                return datetime(int(m.group("y1")), _MONTHS[m.group("m1")[:3].lower()], int(m.group("d1")))
            if m.group("y2"):
                return datetime(int(m.group("y2")), _MONTHS[m.group("m2")[:3].lower()], int(m.group("d2")))
            return datetime(int(m.group("y3")), int(m.group("m3")), int(m.group("d3")))
        except (KeyError, ValueError):
            pass
    m = QFY_PAT.search(text)
    if m:
        fy = int(m.group("fy2") or m.group("fy"))       # "FY 2026-27" means FY27
        fy = fy + 2000 if fy < 100 else fy
        if m.group("q"):          # Indian FY: Q1 = Apr–Jun of (FY-1)
            q = int(m.group("q"))
            month_end = {1: 6, 2: 9, 3: 12, 4: 3}[q]
            year = fy - 1 if q < 4 else fy
        else:
            month_end, year = (9, fy - 1) if m.group("h") == "1" else (3, fy)
        return (pd.Timestamp(year=year, month=month_end, day=1) + pd.offsets.MonthEnd(0)).to_pydatetime()
    return default


def extract_order_book(text, announced):
    """Return (value ₹ crore, as-of date, snippet) for the company's total order book, or None.
    When a document gives several (segments + total), the largest is the total."""
    if not isinstance(text, str) or not text.strip():
        return None
    t = re.sub(r"\s+", " ", html.unescape(text))
    found = []
    for pat in (OB_AFTER, OB_BEFORE):
        for m in pat.finditer(t):
            gd = m.groupdict()
            mid = gd.get("mid") or ""
            before = t[max(0, m.start() - 30): m.start()]
            is_total = OB_TOTAL.search(before[-20:] + " " + mid) is not None
            if not is_total and (OB_NOT.search(mid) or OB_NOT_BEFORE.search(before)):
                continue
            try:
                v = core.to_crore(gd["num"], gd.get("unit"), gd.get("cur"))
            except (ValueError, TypeError):
                continue
            if not 1 <= v <= 5_00_000:
                continue
            ctx = t[max(0, m.start() - 60): m.end() + 80]
            found.append((round(v, 2), _date_from(ctx, announced), t[max(0, m.start() - 30): m.end() + 30].strip()))
    if not found:
        return None
    return max(found, key=lambda f: f[0])


# ── Execution period ─────────────────────────────────────────────────
_EXEC_WORD = r"(?:execut\w*|complet\w*|deliver\w*|supply|supplied|implement\w*|commission\w*|tenure|duration|period|timeline|time\s*frame|span)"
EXEC_NUM = re.compile(
    _EXEC_WORD + r"[^.;|]{0,50}?\b(?P<n>\d{1,3}(?:\.\d)?)\s*(?:\(\s*\w+\s*\)\s*)?(?P<u>months?|mths?|years?|yrs?)\b"
    r"|\b(?:over|within|in)\s*(?:a\s*period\s*of\s*)?(?P<n2>\d{1,3}(?:\.\d)?)\s*(?:\(\s*\w+\s*\)\s*)?(?P<u2>months?|years?)\b"
    r"|\bfor\s*(?:the|a)\s*period\s*of\s*(?P<n3>\d{1,3}(?:\.\d)?)\s*(?P<u3>months?|years?)\b", re.I)
EXEC_BY = re.compile(_EXEC_WORD + r"[^.;|]{0,40}?\bby\s*(?:the\s*end\s*of\s*)?(?P<m>[A-Za-z]{3,9})[,\s]*(?P<y>20\d{2})\b", re.I)
EXEC_NOT = re.compile(r"\b(warranty|defect liability|guarantee|O&M after|maintenance after|payment|credit|lock.?in)\b", re.I)


def extract_exec_months(text, announced):
    """Execution period in months stated in the filing, or None."""
    if not isinstance(text, str) or not text.strip():
        return None
    t = re.sub(r"\s+", " ", html.unescape(text))
    for m in EXEC_NUM.finditer(t):
        if EXEC_NOT.search(t[max(0, m.start() - 40): m.end()]):
            continue
        n = m.group("n") or m.group("n2") or m.group("n3")
        u = (m.group("u") or m.group("u2") or m.group("u3")).lower()
        months = float(n) * (12 if u.startswith("y") else 1)
        if 1 <= months <= 180:
            return round(months, 1)
    for m in EXEC_BY.finditer(t):
        try:
            end = datetime(int(m.group("y")), _MONTHS[m.group("m")[:3].lower()], 28)
        except KeyError:
            continue
        months = (end - announced).days / 30.4
        if 1 <= months <= 180:
            return round(months, 1)
    return None


def remaining_value(value, announced, exec_months, today):
    """Straight-line estimate of the part of an order not yet executed."""
    if value is None or value != value:
        return None
    em = exec_months if exec_months and exec_months == exec_months else DEFAULT_EXEC_MONTHS
    elapsed = (pd.Timestamp(today) - pd.Timestamp(announced)).days / 30.4
    return max(0.0, value * (1 - elapsed / em))


def company_pending(g, ob_rows, rev, today, mcap=None):
    """Unexecuted order book for one company.

    g       : the company's orders (all history) with columns date, order_cr, exec_months
    ob_rows : the company's reported order-book records (as_of, value_cr, ...)
    Returns a dict; 'basis' is 'reported' or 'estimated'.
    """
    today = pd.Timestamp(today)
    # orders tagged CHECK (bigger than 3× revenue or the whole market cap) are left out until verified
    ok = [not core.is_suspect(v, rev, mcap) for v in g["order_cr"]]
    gg = g[ok]
    rem = [remaining_value(v, d, em, today) for v, d, em in zip(gg["order_cr"], gg["date"], gg["exec_months"])]
    est = float(np.nansum([r for r in rem if r is not None])) if any(r is not None for r in rem) else None
    out = {"est_cr": est, "basis": "estimated", "pend_cr": est,
           "ob_cr": None, "ob_date": None, "ob_src": None, "ob_url": None, "ob_snip": None,
           "new_after_cr": None, "exec_since_cr": None, "ob_ignored": None, "n_excluded": int(len(g) - len(gg))}
    if ob_rows is not None and len(ob_rows):
        ob = ob_rows.sort_values(["as_of", "value_cr"]).iloc[-1]
        as_of = pd.Timestamp(ob["as_of"])
        age = (today - as_of).days
        if rev and ob["value_cr"] > OB_MAX_X_REVENUE * rev:
            out["ob_ignored"] = f"reported ₹{ob['value_cr']:,.0f} Cr is over {OB_MAX_X_REVENUE}× revenue — looks misread"
        elif age <= OB_MAX_AGE_DAYS:
            after = gg[gg["date"] > as_of]["order_cr"].sum(min_count=1)
            after = 0.0 if after != after else float(after)
            executed = (rev or 0) * age / 365.0
            pend = max(0.0, float(ob["value_cr"]) + after - executed)
            out.update({"basis": "reported", "pend_cr": pend, "ob_cr": float(ob["value_cr"]),
                        "ob_date": as_of.strftime("%Y-%m-%d"), "ob_src": ob.get("source"),
                        "ob_url": ob.get("url") if isinstance(ob.get("url"), str) else None,
                        "ob_snip": ob.get("snippet") if isinstance(ob.get("snippet"), str) else None,
                        "new_after_cr": after, "exec_since_cr": executed})
    return out
