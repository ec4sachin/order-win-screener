"""Runs before every scan. Each case is a real mistake found earlier; if any comes back, the scan
stops (and the dashboard keeps its last good data) instead of publishing wrong numbers.
Add a new line here whenever a new mistake is found."""
import math
import sys

from screener import core

VALUE_CASES = [  # (text, expected ₹ crore or None when no order value should be read)
    ("Nature of order components Order value ₹22 crores in aggregate", 22.0),                       # Kavveri
    ("A leading Indian bank with a total loan portfolio of ₹1,40,327 cr has selected Intellect", None),  # Intellect
    ("HCLTech has signed a multi-year deal with a leading US bank, a USD 14.7 billion company", None),     # HCL
    ('WABAG records all-time high Rs. 194 Bn order book', None),                                     # WABAG
    ("A bank with deposits of Rs 3,40,000 crore has chosen our core banking suite", None),
    ("The order book now stands at Rs 5,000 Cr after receiving a work order of Rs 320 Cr from BHEL", 320.0),
    ("Company has received an order worth Rs. 125.50 Crore from NHAI", 125.5),
    ("Received purchase order aggregating to Rs 4,50,00,000/- (inclusive of GST)", 4.5),
    ("Secured export order of USD 12 million from a European client", 105.6),
    ("Award of Order / Receipt of Order | Rs. 45.6 Cr from Central Railway for signalling works", 45.6),
    ("Magellanic Cloud Contract Worth &#8377;29.13 Crore", 29.13),
    ("Unitern Bags Third Transcon Mandate for ₹250 Cr GDV Ramdev Plaza", None),                 # Arisinfra
    ("The Cost of Project works out to Rs. 550 crores", None),                                   # Sukhjit
    ("Contract valued at GYD$ 7,455,455,867 (35.42 Million)", None),                         # Ashoka (Guyana $)
    ("1 to 750 751 to 1500 1501 to 3000 Above 3000 Crore", None),                               # Swan value bands
    ("In March 2026, Bank had shareholders' funds of ₹19,974 cr and deposits", None),           # Intellect client
    ("with the government launching the massive ₹65,000 crore Amaravati capital project", None),  # Steel Exchange
    ("disbursed more than US$25 billion across 1.4 million transactions", None),
    ("Received order worth Rs 1.2 lakh crore from Ministry of Defence", 120000.0),
    ("Its global order book has scaled to Rs. 23,650 Crore (approx. US$2.5 billion)", None),      # Welspun
    ("Received an order valued at USD 412.5 Million (~₹4,000 crore) from a US client", 3630.0),
    ("received a total contract value of Rs. 534,73,08,872.24/- for 5 years", 534.73),          # Sical
    ("Received an order for supply of 4,955 BOXNHL wagons valued at INR 1716.90 crores plus GST", 1716.9),                                   # Titagarh
]
FILTER_CASES = [  # (exchange, headline, is it an order win?)
    ("NSE", "Action(s) taken or orders passed | Imposition of Fine for non compliance", False),        # Kavveri fine
    ("NSE", "General Updates | Tender Offer for USD Senior Secured Notes under Global Medium Term Note", False),  # Shriram
    ("NSE", "Updates | Cancellation of Letter of Award aggregating to ₹1,641.91 crore", False),        # Vikran
    ("NSE", "Press Release | Gross Order Value rose 48% YoY to INR 16,683 Cr", False),                 # Swiggy
    ("NSE", "Outcome of Board Meeting | non convertible debentures up to Rs. 25,000 crore", False),     # Reliance
    ("NSE", "Bagging/Receiving of orders/contracts | Bagging/Receiving of orders/contracts", True),
    ("NSE", "Press Release | BEL receives orders worth Rs. 1011 Crore", True),
    ("BSE", "Award of Order / Receipt of Order | Receipt of work order from NHAI", True),
    ("NSE", 'Press Release | titled "TCIL Q2 FY27 profits remain resilient, with PBT at Rs. 848 Mn despite global headwinds"', False),  # Thomas Cook
    ("NSE", 'Press Release | Wonderla Holidays Limited has informed the Exchange regarding a press release titled "Press release"', False),  # Wonderla
    ("NSE", "Press Release | investment by NH Investment & Securities Co., Ltd. amounting to Rs. 900 Crore in our subsidiary", False),  # Choice
    ("NSE", "Updates | receipt of the confirmation from MIDC for providing infrastructure for the proposed project", False),  # Sukhjit
    ("NSE", "Outcome of Board Meeting | approved acquisition for a purchase consideration of ₹3,100 lakhs", False),  # Aeroflex
    ("NSE", 'Press Release | titled "Jyoti Structures Secures ₹648.91 Crore Power Grid Order"', True),
    ("NSE", "General Updates | securing order for 2,583 BOXNHL wagons worth INR 1,140 crore from the Ministry of Railways", True),
    ("NSE", "Updates | Receipt of Letter of Award for supply of additional power from a new 800 MW Thermal Power Project", True),  # Adani Power
    ("NSE", 'Press Release | titled "SEPC Bags Massive Rs. 673 Crore SAIL Expansion Project"', True),       # SEPC
    ("NSE", "General Updates | Welspun Corp Limited has informed the Exchange about General Updates - Receipt of new Orders in the USA", True),
    ("NSE", 'Press Release | titled "Receipt of Significant Order for Supply of Dry-Type Shunt Reactors"', True),
    ("NSE", "General Updates | Commercial Syn Bags Limited has informed the Exchange about General Updates -Expansion", False, "Commercial Syn Bags Limited"),
    ("NSE", 'Press Release | Wonderla Holidays Limited regarding a press release titled "Press release"', False, "Wonderla Holidays Limited"),
    ("NSE", 'Press Release | titled "Hitachi Energy secures India s grid future with major manufacturing expansion"', False),
    ("NSE", 'Press Release | titled "Omaxe Group Secures Rs. 500 Crore Funding from Oaktree"', False),
    ("NSE", "Updates | Intimation in connection with the receipt of Rectification Order", False),
    ("NSE", 'Press Release | titled "AXISCADES secures ₹100 Cr Defence Radar Subsystem Contract, bolstering high-margin Embedded Systems Growth"', True),
    ("NSE", "Press Release | Hubballi-Dharwad awards Genesys Digital Twin 3D Map Contract", True),
    ("NSE", "News Verification | The Exchange has sought clarification from Data Patterns with respect to news item captioned AMCA order", False),
    ("NSE", 'Press Release | titled "Jindal Stainless units win multiple CII National Awards for energy efficiency"', False),
]


OB_CASES = [  # (text, company's total order book ₹ crore or None)
    ("The total accumulated order book including this contract for upgradation of Kavach system is Rs.4,029.05 Crores.", 4029.05),
    ("WABAG records all-time high Rs. 194 Bn order book in Q1 FY 2026-27", 19400.0),
    ("Secures Landmark Project in Nandi Hills, Boosts Order Book by Rs. 100 Crore", None),
    ("Ceigall India Strengthens Order Book with Fifth Win of INR 274 Crore", None),
    ("targeting ₹1,000 crore order book", None),
    ("Defence segment order book ₹4,000 Cr; total order book ₹9,000 Cr as at 30.09.2026", 9000.0),
    ("Bid pipeline of ₹50,000 crore; order book at ₹7,200 crore", 7200.0),
]
EXEC_CASES = [  # (text, execution period in months or None)
    ("to be completed with 24 months", 24),
    ("for the period of 3 years and valued at ₹ 303.17 crore", 36),
    ("The project is to be executed over a period of 30 (thirty) months", 30),
    ("with a warranty period of 60 months", None),
    ("Payment within 30 days of invoice", None),
]


def rupee_glyph_case():
    """'₹' drawn in a rupee font and read as '2': the reader must turn it back into ₹."""
    def ch(t, font): return {"text": t, "fontname": font}
    chars = [ch(c, "ABCDEF+Arial") for c in "Order value "] + [ch("2", "GHIJKL+RupeeFont")] + \
            [ch(c, "ABCDEF+Arial") for c in "22 crores"]
    core.repair_rupee_chars(chars)
    return "".join(c["text"] for c in chars)


def main():
    fails = []
    for text, exp in VALUE_CASES:
        v = core.extract_order_value(text)[0]
        if not ((exp is None and math.isnan(v)) or v == exp):
            fails.append(f"value  {text[:70]!r}: got {v}, expected {exp}")
    for case in FILTER_CASES:
        ex, head, exp = case[:3]
        comp = case[3] if len(case) > 3 else ""
        if core.is_order_win(ex, head, "", comp) != exp:
            fails.append(f"filter {head[:70]!r}: expected {exp}")
    from datetime import datetime
    from screener import orderbook as obk
    when = datetime(2026, 11, 20)
    for text, exp in OB_CASES:
        r = obk.extract_order_book(text, when)
        if (r[0] if r else None) != exp:
            fails.append(f"order book {text[:60]!r}: got {r[0] if r else None}, expected {exp}")
    for text, exp in EXEC_CASES:
        if obk.extract_exec_months(text, when) != exp:
            fails.append(f"execution {text[:60]!r}: expected {exp}")
    if rupee_glyph_case() != "Order value ₹22 crores":
        fails.append("rupee glyph repair failed: " + rupee_glyph_case())
    if fails:
        print("SELF-TEST FAILED — scan stopped so wrong numbers are not published:\n  " + "\n  ".join(fails))
        sys.exit(1)
    print(f"Self-test passed ({len(VALUE_CASES) + len(FILTER_CASES) + len(OB_CASES) + len(EXEC_CASES) + 1} checks)")


if __name__ == "__main__":
    main()
