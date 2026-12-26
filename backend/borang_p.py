"""
Borang P draft for a partnership, and the CP30 its precedent partner gives
each partner, under LHDN's field numbers (Borang P 2025, CP3). Like
borang_b.py, this is a draft to copy into MyTax. Sole proprietors never use it.

How LHDN splits the income (Borang P explanatory notes, Part G item f):
  divisible income (A2) = the business's adjusted income, after taking off
                          what partners were paid as benefits
  partner's adjusted income (CP30 A13) = share of A2 + their own benefits
  partner's statutory income = A13 - their share of capital allowance
The last figure is what the partner puts in B2 of their own Borang B.
"""

import borang_b
import companies
import receipts
import storage
import tax

FORM_YEAR = 2025

# CP30 items A2 to A11.
BENEFITS = [("a2", "Interest on capital or loan"), ("a3", "Salary, allowance, bonus, EPF"), ("a4", "Stock taken"),
            ("a5", "Cash taken"), ("a6", "Travel and accommodation"), ("a7", "Vehicle benefit"), ("a8", "Telephone"),
            ("a9", "Fees and subscriptions"), ("a10", "Medical"), ("a11", "General expenses")]
PARTNER_INPUTS = BENEFITS + [("ca_bf", "Unused capital allowance from earlier years")]
INPUTS = [("b1", "B1", "Interest received, logged in the ledger as income"),
          ("b2", "B2", "Rent or royalties received, logged in the ledger as income"),
          ("c3", "C3", "Donations to approved institutions, logged as an expense"),
          ("drawn", "A3", "Partner benefits (below) that were logged as Owner Withdrawal")]


def clean_inputs(raw: dict) -> dict:
    """Raises ValueError with a message for the user."""
    names = {p["name"] for p in companies.profile()["partners"]}
    partners = {}
    for name, values in (raw.get("partners") or {}).items():
        if name not in names:
            raise ValueError(f"{name} is not on the Company page")
        partners[name] = borang_b.clean_amounts(values, {k for k, _ in PARTNER_INPUTS})
    return {"amounts": borang_b.clean_amounts(raw.get("amounts"), {k for k, *_ in INPUTS}),
            "disallowed": sorted({int(i) for i in raw.get("disallowed") or []}), "partners": partners}


def get_inputs(year: int) -> dict:
    return borang_b.load(year) or {"amounts": {}, "disallowed": [], "partners": {}}


def save_inputs(year: int, raw: dict):
    borang_b.store(year, clean_inputs(raw))


def _split(total: int, shares: list) -> list:
    """Whole ringgit by share; the last partner takes the odd ringgit."""
    out = [round(total * s / 100) for s in shares[:-1]]
    return out + [total - sum(out)] if shares else []


def draft(year: int) -> dict:
    company, saved = companies.profile(), get_inputs(year)
    get = lambda k: float(saved["amounts"].get(k, 0))
    ws = tax.form_b_worksheet(year)
    pl, bs = ws["pl"], ws["balance_sheet"]
    assets = storage.list_assets()
    ca = borang_b.capital_allowance(year, assets)
    expenses = [t for t in storage.list_transactions()
                if str(t["date"]).startswith(str(year)) and borang_b.can_be_personal(t)]
    disallowed = round(sum(float(t["amount"]) for t in expenses if t["id"] in saved["disallowed"]), 2)

    profit = round(pl["net_profit"], 2)
    not_business = get("b1") + get("b2")
    added_back = round(disallowed + get("c3") + ca["added_back"], 2)
    divisible = int(profit - not_business + added_back - get("drawn"))

    partners = company["partners"]
    shares = [float(p["share"]) for p in partners]
    parts = {k: _split(int(v), shares) for k, v in (("a1", divisible), ("a15", ca["total"]), ("b1", get("b1")),
                                                   ("b2", get("b2")), ("c3", get("c3")))}
    cp30 = []
    for i, p in enumerate(partners):
        own = saved["partners"].get(p["name"], {})
        f = {k.upper(): int(own.get(k, 0)) for k, _ in BENEFITS}
        f["A1"] = parts["a1"][i]
        f["A12"] = sum(int(own.get(k, 0)) for k, _ in BENEFITS)
        f["A13"] = f["A1"] + f["A12"]
        f["A15"] = parts["a15"][i]
        f["B1"], f["B2"], f["C3"] = parts["b1"][i], parts["b2"][i], parts["c3"][i]
        income = max(0, f["A13"])
        available = f["A15"] + int(own.get("ca_bf", 0))
        used = min(available, income)
        cp30.append({"n": i + 1, "name": p["name"], "share": shares[i], "fields": f, "ca_used": used,
                     "ca_cf": available - used, "statutory": income - used, "loss": max(0, -f["A13"])})

    exp = {label: round(amount) for label, amount, _ in pl["expense_lines"]}
    h = {"H2": round(pl["turnover"]), "H6": 0}
    h["H7"] = h["H2"]
    h["H10"], h["H11"] = round(get("b1")), round(get("b2"))
    h["H12"] = round(pl["total_other_income"]) - h["H10"] - h["H11"]
    h["H13"] = h["H10"] + h["H11"] + h["H12"]
    for field, label in (("H14", "Interest on loans"), ("H15", "Salaries and wages"), ("H16", "Rental / lease"),
                         ("H18", "Commissions"), ("H22", "Promotion and advertisement"), ("H23", tax.OTHER_EXPENSES)):
        h[field] = exp.get(label, 0)
    h["H24"] = sum(h[k] for k in ("H14", "H15", "H16", "H18", "H22", "H23"))
    h["H25"] = h["H7"] + h["H13"] - h["H24"]
    h["H26"] = round(added_back)
    vehicles = sum(float(a["cost"]) - float(a["dep"]) for a in assets
                   if a["ca_class"] in borang_b.CARS + ("commercial",))
    h["H29"] = round(vehicles)
    h["H28"] = round(bs["fixed_assets"]) - h["H29"]
    h["H31"] = h["H28"] + h["H29"]
    h["H34"], h["H37"] = round(bs["debtors"]), round(bs["cash"])
    h["H39"] = h["H34"] + h["H37"]
    h["H40"] = h["H31"] + h["H39"]
    h["H41"], h["H42"] = round(bs["loans"]), round(bs["creditors"])
    h["H44"] = h["H41"] + h["H42"]
    h["H45"] = round(sum(float(t["amount"]) * (1 if t["type"] == "in" else -1) for t in storage.list_transactions()
                         if t["category"] == tax.CAPITAL_IN and str(t["date"])[:4] <= str(year)))
    h["H47"], h["H48"] = h["H25"], round(bs["drawings"])
    h["H49"] = h["H40"] - h["H44"] - h["H45"]
    h["H46"] = h["H49"] - h["H47"] + h["H48"]          # the balancing figure: the ledger isn't double-entry

    started = company.get("commenced") or ""
    fields = {"A2": divisible, "A3": sum(c["fields"]["A12"] for c in cp30), "A4": 0, "A5": int(ca["total"]),
              "B1": int(get("b1")), "B2": int(get("b2")), "C3": int(get("c3"))}
    return {"year": year, "company": company["name"], "inputs": saved, "fields": fields, "h": h, "cp30": cp30, "ca": ca,
            "period": [max(f"{year}-01-01", started), f"{year}-12-31"],
            "work": {"profit": profit, "not_business": not_business, "disallowed": disallowed, "donations": get("c3"),
                     "assets_added_back": ca["added_back"], "drawn": get("drawn")},
            "can_disallow": expenses, "warnings": _warnings(year, started, shares, ca, fields, get, bs, h)}


def _warnings(year, started, shares, ca, fields, get, bs, h) -> list:
    out = []
    if year != FORM_YEAR:
        out.append(f"Field numbers are from LHDN's {FORM_YEAR} form. Check them against the {year} form.")
    if started and str(year) < started[:4]:
        out.append(f"The business started on {started}, so there is no Borang P for {year}.")
    elif started[:4] == str(year):
        out.append(f"First year: the figures cover {started} to 31 December {year} only.")
    if not shares or abs(sum(shares) - 100) > 0.01:
        out.append("The partners' shares don't add up to 100%. Set them on the Company page first.")
    if get("drawn") > bs["drawings"]:
        out.append("The benefits marked as Owner Withdrawal are more than the withdrawals in the ledger.")
    if fields["A3"] - get("drawn") > h["H24"]:
        out.append("Partner benefits are more than all the expenses in the ledger. Only enter amounts that were logged.")
    if ca["undated"]:
        out.append(f"No capital allowance for {', '.join(ca['undated'])}: add the purchase date and type on the Assets page.")
    missing = receipts.missing(year)
    if missing:
        out.append(f"{len(missing)} expenses (RM {sum(float(t['amount']) for t in missing):,.2f}) have no receipt. "
                   "LHDN can disallow them.")
    return out


