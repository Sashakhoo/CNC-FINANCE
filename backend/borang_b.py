"""
Borang B draft: every figure the owner copies into MyTax, under LHDN's own
field numbers (Borang B 2025, CP4A). LHDN takes this return online only and
its PDF is a reference sample, so this makes a draft to copy from, not a form
to submit. No IC, tax or bank numbers are stored: those are typed into MyTax.

The ledger gives net profit (tax.form_b_worksheet). On top of that:
  + personal costs and equipment that were logged as business expenses
  - job wages that were logged as business income (they go in B7)
  - capital allowance on the asset register
What the ledger can't know (reliefs, PCB, CP500, ...) is typed in once per
year and kept in `tax_inputs`.
"""
import json
import math

import receipts
import storage
import tax

FORM_YEAR = 2025  # the Borang B these field numbers and limits come from

# --- capital allowance (Schedule 3, ITA 1967) ------------------------------

# class: (label, initial %, annual %)
CA_CLASSES = {
    "ict": ("Computer, phone, tablet or software", 40, 20),
    "office": ("Office equipment, furniture, fittings", 20, 10),
    "machinery": ("General plant and machinery", 20, 14),
    "heavy": ("Heavy machinery", 20, 20),
    "commercial": ("Van, lorry or other commercial vehicle", 20, 20),
    "car_new": ("Car, bought new", 20, 20),
    "car_used": ("Car, bought used", 20, 20),
}
CARS = ("car_new", "car_used")
CAR_LIMIT, CAR_LIMIT_NEW, CAR_NEW_MAX_PRICE = 50000.0, 100000.0, 150000.0
SMALL_ASSET, SMALL_ASSET_YEARLY = 2000.0, 20000.0


def init_db():
    with storage.get_conn() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS tax_inputs (year INTEGER PRIMARY KEY, data TEXT NOT NULL, "
                     "updated_at TEXT DEFAULT CURRENT_TIMESTAMP)")
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(assets)")}
        for col, ddl in (("purchased", "TEXT NOT NULL DEFAULT ''"), ("ca_class", "TEXT NOT NULL DEFAULT ''"),
                         ("expensed", "INTEGER NOT NULL DEFAULT 0")):
            if col not in cols:
                conn.execute(f"ALTER TABLE assets ADD COLUMN {col} {ddl}")


def qualifying_cost(cost: float, ca_class: str) -> float:
    if ca_class not in CARS:
        return cost
    return min(cost, CAR_LIMIT_NEW if ca_class == "car_new" and cost <= CAR_NEW_MAX_PRICE else CAR_LIMIT)


def capital_allowance(year: int, assets: list) -> dict:
    """Allowance for `year`, assuming it was also claimed every year since
    each purchase. Small assets are written off in the year they're bought,
    up to the yearly limit; the rest of that year's go at normal rates."""
    rows, undated, small_used = [], [], {}
    for a in sorted(assets, key=lambda a: (a["purchased"], a["id"])):
        if not a["purchased"] or a["ca_class"] not in CA_CLASSES:
            undated.append(a["name"])
            continue
        bought = int(a["purchased"][:4])
        if bought > year:
            continue
        cost, cls = float(a["cost"]), a["ca_class"]
        _, ia, aa = CA_CLASSES[cls]
        base = qualifying_cost(cost, cls)
        used = small_used.get(bought, 0.0)
        if cls not in CARS + ("commercial",) and cost <= SMALL_ASSET and used + cost <= SMALL_ASSET_YEARLY:
            small_used[bought] = used + cost
            claim, rate = (cost if bought == year else 0.0), "100% (small asset)"
        else:
            left = base
            for y in range(bought, year + 1):
                claim = min(left, base * (ia + aa if y == bought else aa) / 100)
                left -= claim
            rate = f"{ia}% + {aa}%" if bought == year else f"{aa}%"
        if round(claim, 2) > 0:
            rows.append({"name": a["name"], "purchased": a["purchased"], "cost": cost, "base": base,
                         "rate": rate, "claim": round(claim, 2)})
    added_back = sum(float(a["cost"]) for a in assets if a["expensed"] and a["purchased"][:4] == str(year))
    return {"rows": rows, "total": round(sum(r["claim"] for r in rows), 2), "undated": undated,
            "added_back": round(added_back, 2)}


# --- reliefs (Bahagian H) ---------------------------------------------------
# field: (label, overall limit, [(input key, label, own limit, RM per unit)])
# "RM per unit" turns a count into money: 2 children x RM2,000.

RELIEFS = [
    ("H2", "Parents' and grandparents' medical", 8000, [
        ("h2_medical", "Parents' medical, dental, special needs or carer", None, None),
        ("h2_checkup", "Parents' full check-up and vaccination", 1000, None)]),
    ("H3", "Basic support equipment for a disabled self, spouse, child or parent", 6000, [("h3", "", None, None)]),
    ("H4", "Disabled individual (1 = yes)", 7000, [("h4", "", 1, 7000)]),
    ("H5", "Your own education fees", 7000, [
        ("h5_course", "Your own diploma, degree, Masters or PhD", None, None),
        ("h5_skills", "Recognised upskilling course", 2000, None)]),
    ("H6-H8", "Medical for self, spouse or child", 10000, [
        ("h6_medical", "Serious illness or fertility treatment", None, None),
        ("h6_vaccine", "Vaccination", 1000, None),
        ("h6_dental", "Dental", 1000, None),
        ("h7", "Full check-up, health devices, mental health", 1000, None),
        ("h8", "Learning disability diagnosis or therapy (child)", 6000, None)]),
    ("H9", "Lifestyle: books, personal computer or phone, internet, courses", 2500, [("h9", "", None, None)]),
    ("H10", "Sports: equipment, facilities, gym", 1000, [("h10", "", None, None)]),
    ("H11", "Breastfeeding equipment (once every 2 years)", 1000, [("h11", "", None, None)]),
    ("H12", "Childcare or kindergarten fees (child 6 and below)", 3000, [("h12", "", None, None)]),
    ("H13", "SSPN net savings", 8000, [("h13", "", None, None)]),
    ("H14", "Spouse with no income, or alimony", 4000, [("h14", "", None, None)]),
    ("H15", "Disabled spouse (1 = yes)", 6000, [("h15", "", 1, 6000)]),
    ("H16", "Children", None, [
        ("h16a", "Children under 18 (how many)", 20, 2000),
        ("h16b_2000", "Children 18+ still studying, RM2,000 each (how many)", 20, 2000),
        ("h16b_8000", "Children 18+ in higher education, RM8,000 each (how many)", 20, 8000),
        ("h16c_8000", "Disabled children, RM8,000 each (how many)", 20, 8000),
        ("h16c_16000", "Disabled children in higher education, RM16,000 each (how many)", 20, 16000)]),
    ("H17", "Life insurance and EPF", 7000, [
        ("h17_life", "Life insurance or voluntary EPF", 3000, None),
        ("h17_epf", "EPF", 4000, None)]),
    ("H18", "Private retirement scheme (PRS) or annuity", 3000, [("h18", "", None, None)]),
    ("H19", "Education and medical insurance", 4000, [("h19", "", None, None)]),
    ("H20", "SOCSO and EIS", 350, [("h20", "", None, None)]),
    ("H21", "EV charging or food waste composter", 2500, [("h21", "", None, None)]),
    ("H22", "First home loan interest", 7000, [
        ("h22_500", "First home loan interest, home up to RM500,000", 7000, None),
        ("h22_750", "First home loan interest, home RM500,001 to RM750,000", 5000, None)]),
]
OTHER_INPUTS = [
    ("b2", "B2", "Your share of partnership income"),
    ("loss_p", "B15", "Your share of a partnership's loss this year"),
    ("b5", "B5", "Business losses brought forward"),
    ("ca_bf", "B1", "Unused capital allowance brought forward"),
    ("b7", "B7", "Job income (gross, from your EA form)"),
    ("b9", "B9", "Rental income"),
    ("b10", "B10", "Interest, royalties and similar (taxable only)"),
    ("b18", "B18", "Donations to approved institutions"),
    ("zakat", "B32", "Zakat and fitrah paid"),
    ("pcb", "B38", "PCB deducted from your salary"),
    ("s107d", "B38", "Section 107D tax deducted (2% on commission)"),
    ("cp500", "B38", "CP500 instalments paid"),
]
INPUT_KEYS = {k for _, _, _, parts in RELIEFS for k, *_ in parts} | {k for k, *_ in OTHER_INPUTS}


def clean_amounts(raw: dict | None, allowed: set) -> dict:
    """Raises ValueError with a message for the user."""
    amounts = {}
    for k, v in (raw or {}).items():
        if k not in allowed:
            raise ValueError(f"Unknown field {k}")
        v = float(v or 0)
        if not math.isfinite(v) or v < 0 or v > 1e9:
            raise ValueError("Amounts must be zero or more")
        if v:
            amounts[k] = v
    return amounts


def clean_inputs(raw: dict) -> dict:
    amounts = clean_amounts(raw.get("amounts"), INPUT_KEYS)
    if amounts.get("h22_500") and amounts.get("h22_750"):
        raise ValueError("H22 is for one home: fill in only one of the two lines")
    return {"amounts": amounts, **{k: sorted({int(i) for i in raw.get(k) or []}) for k in ("personal", "wages")}}


def load(year: int) -> dict | None:
    with storage.get_conn() as conn:
        r = conn.execute("SELECT data FROM tax_inputs WHERE year = ?", (year,)).fetchone()
    return json.loads(r["data"]) if r else None


def store(year: int, clean: dict):
    data = json.dumps(clean)
    with storage.get_conn() as conn:
        conn.execute("INSERT INTO tax_inputs(year, data) VALUES (?, ?) ON CONFLICT(year) DO UPDATE SET "
                     "data = excluded.data, updated_at = CURRENT_TIMESTAMP", (year, data))


def get_inputs(year: int) -> dict:
    return load(year) or {"amounts": {}, "personal": [], "wages": []}


def save_inputs(year: int, raw: dict):
    store(year, clean_inputs(raw))


def relief_rows(amounts: dict) -> list:
    rows = [{"field": "H1", "label": "Individual and dependent relatives", "claimed": tax.PERSONAL_RELIEF,
             "allowed": int(tax.PERSONAL_RELIEF)}]
    for field, label, limit, parts in RELIEFS:
        claimed = allowed = 0.0
        for key, _, cap, unit in parts:
            v = amounts.get(key, 0.0)
            capped = min(v, cap) if cap is not None else v
            if unit:
                v, capped = int(v) * unit, int(capped) * unit
            claimed += v
            allowed += capped
        if claimed:
            rows.append({"field": field, "label": label.replace(" (1 = yes)", ""), "claimed": claimed,
                         "allowed": int(min(allowed, limit) if limit is not None else allowed)})
    return rows


# --- the draft --------------------------------------------------------------

def can_be_personal(t: dict) -> bool:
    return t["type"] == "out" and t["category"] not in (
        {tax.DRAWINGS, tax.CAPITAL_IN} | tax.LOAN_CATEGORIES | tax.SALES_RETURNS)


def _can_be_wages(t: dict) -> bool:
    return t["type"] == "in" and t["category"] == "Other Income"


def draft(year: int) -> dict:
    saved = get_inputs(year)
    amounts = saved["amounts"]
    get = lambda k: int(amounts.get(k, 0))             # the form takes whole ringgit
    txs = [t for t in storage.list_transactions() if str(t["date"]).startswith(str(year))]
    can_personal = [t for t in txs if can_be_personal(t)]
    can_wages = [t for t in txs if _can_be_wages(t)]
    total = lambda rows, ids: round(sum(float(t["amount"]) for t in rows if t["id"] in ids), 2)
    personal, wages = total(can_personal, saved["personal"]), total(can_wages, saved["wages"])

    ledger_profit = round(tax.form_b_worksheet(year)["pl"]["net_profit"], 2)
    ca = capital_allowance(year, storage.list_assets())
    adjusted = round(ledger_profit - wages + personal + ca["added_back"], 2)
    ca_available = round(ca["total"] + amounts.get("ca_bf", 0.0), 2)
    ca_used = min(ca_available, max(0.0, adjusted))
    loss = int(max(0.0, -adjusted)) + get("loss_p")

    b = {"B1": int(max(0.0, adjusted) - ca_used), "B2": get("b2")}
    b["B4"] = b["B1"] + b["B2"]
    b["B5"] = min(get("b5"), b["B4"])
    b["B6"] = b["B4"] - b["B5"]
    b["B7"], b["B9"], b["B10"] = get("b7"), get("b9"), get("b10")
    b["B12"] = b["B6"] + b["B7"] + b["B9"] + b["B10"]
    b["B14"] = b["B12"]
    b["B15"] = min(loss, b["B14"])
    b["B16"] = b["B14"] - b["B15"]
    b["B18"] = min(get("b18"), int(b["B12"] * 0.10), b["B16"])
    b["B19"] = b["B21"] = b["B23"] = b["B16"] - b["B18"]
    reliefs = relief_rows(amounts)
    b["B24"] = sum(r["allowed"] for r in reliefs)
    b["B25"] = max(0, b["B23"] - b["B24"])
    lower, rate = 0, 0.0
    for upper, r in tax.TAX_BANDS:
        rate = r
        if b["B25"] <= upper:
            break
        lower = upper
    first_tax = round(tax.band_tax(lower), 2)
    rest_tax = round((b["B25"] - lower) * rate, 2)
    b["B28a"], b["B28b"] = first_tax, rest_tax
    b["B29"] = b["B30"] = b["B31"] = round(first_tax + rest_tax, 2)
    rebate = tax.TAX_REBATE if b["B25"] <= tax.REBATE_LIMIT else 0.0
    zakat = round(amounts.get("zakat", 0.0), 2)
    b["B32"] = round(rebate + zakat, 2)
    b["B33"] = b["B36"] = round(max(0.0, b["B31"] - b["B32"]), 2)
    b["B38"] = round(sum(amounts.get(k, 0.0) for k in ("pcb", "s107d", "cp500")), 2)
    b["B39"] = round(b["B36"] - b["B38"], 2)

    return {"year": year, "inputs": saved, "fields": b, "reliefs": reliefs,
            "business": {"ledger_profit": ledger_profit, "wages": wages, "personal": personal,
                         "assets_added_back": ca["added_back"], "adjusted": adjusted, "ca_available": ca_available,
                         "ca_used": round(ca_used, 2), "ca_cf": round(ca_available - ca_used, 2),
                         "loss_cf": loss - b["B15"], "losses_bf_left": get("b5") - b["B5"]},
            "ca": ca, "band": {"first": lower, "rest": b["B25"] - lower, "rate": round(rate * 100, 2)},
            "rebate": rebate, "zakat": zakat,
            "payments": {k: amounts.get(k, 0.0) for k in ("pcb", "s107d", "cp500")},
            "can_personal": can_personal, "can_wages": can_wages,
            "warnings": _warnings(year, saved, ca, wages, b, get)}


def _warnings(year, saved, ca, wages, b, get) -> list:
    out = []
    if year != FORM_YEAR:
        out.append(f"Field numbers and relief limits are from LHDN's {FORM_YEAR} form. Check them against the {year} form.")
    if wages and not b["B7"]:
        out.append("You marked some deposits as job wages, but B7 is empty. Enter the gross pay from your EA form.")
    if b["B7"] and not wages:
        out.append("B7 has job income. If that pay is also in the ledger, mark those deposits as wages so it isn't taxed twice.")
    if ca["undated"]:
        out.append(f"No capital allowance for {', '.join(ca['undated'])}: add the purchase date and type on the Assets page.")
    for a in storage.list_assets():
        if a["ca_class"] == "car_new" and CAR_NEW_MAX_PRICE < float(a["cost"]) <= 250000:
            out.append(f"{a['name']}: RM50,000 limit used. Some guides allow RM100,000 for new cars up to RM250,000; ask your tax agent.")
    if get("b18") > b["B18"]:
        out.append("Donations were limited to 10% of total income (B12).")
    missing = receipts.missing(year)
    if missing:
        out.append(f"{len(missing)} expenses (RM {sum(float(t['amount']) for t in missing):,.2f}) have no receipt. "
                   "LHDN can disallow them.")
    return out
