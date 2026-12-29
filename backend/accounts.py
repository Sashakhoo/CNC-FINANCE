"""
Management account for one calendar year: the profit and loss and balance
sheet a sole proprietor or partnership signs and gives to a bank or agency.

The figures are tax.form_b_worksheet's, so they agree with the Form B
worksheet, except that
  - deposits marked as job wages in the Borang B draft are the owner's own
    money put in, and costs marked personal there are drawings;
  - assets bought after the year end are left out.
"""
from datetime import date

import borang_b
import companies
import storage
import tax


def management_account(year: int, today: date = None) -> dict | None:
    """None if the ledger has nothing in `year`."""
    today = today or date.today()
    company = companies.profile()
    everything = storage.list_transactions()
    txs = [t for t in everything if str(t["date"])[:4] == str(year)]
    if not txs:
        return None
    ws = tax.form_b_worksheet(year)
    pl, bs = ws["pl"], ws["balance_sheet"]
    income = dict(pl["other_income"])
    expenses = {c: a for _, _, items in pl["expense_lines"] for c, a in items}

    wages = personal = 0.0
    if not company["is_partnership"]:
        saved = borang_b.get_inputs(year)
        for t in txs:
            cat, amt = t["category"], float(t["amount"])
            if t["id"] in saved["wages"] and t["type"] == "in" and cat == "Other Income":
                wages += amt
                income[cat] = income.get(cat, 0.0) - amt
            elif t["id"] in saved["personal"] and borang_b.can_be_personal(t):
                personal += amt
                if cat in income:                       # money going back out of an income category
                    income[cat] += amt
                else:
                    expenses[cat] = expenses.get(cat, 0.0) - amt
    rows = lambda d: [(c, round(a, 2)) for c, a in d.items() if round(a, 2)]
    income, expenses = rows(income), sorted(rows(expenses), key=lambda r: -r[1])
    total_income, total_expenses = sum(a for _, a in income), sum(a for _, a in expenses)
    profit = pl["turnover"] + total_income - total_expenses

    later = sum(float(a["cost"]) - float(a["dep"]) for a in storage.list_assets()
                if (a["purchased"] or "")[:4] > str(year))
    fixed = bs["fixed_assets"] - later
    assets = fixed + bs["debtors"] + bs["cash"]
    equity = assets - bs["loans"] - bs["creditors"]
    capital_in, drawings = bs["capital_in"] + wages, bs["drawings"] + personal
    # What earlier years left in the bank, less loans still owed then.
    opening = sum(float(t["amount"]) * (1 if t["type"] == "in" else -1) for t in everything
                  if str(t["date"])[:4] < str(year) and t["category"] not in tax.LOAN_CATEGORIES)
    # The ledger is cash basis, so debtors, creditors and assets never passed through profit.
    adjustment = equity - opening - capital_in - profit + drawings

    first = min(str(t["date"])[:10] for t in txs)
    start = max(f"{year}-01-01", min(company.get("commenced") or f"{year}-01-01", first))
    finished = today > date(year, 12, 31)
    end = f"{year}-12-31" if finished else max(today.isoformat(), max(str(t["date"])[:10] for t in txs))
    r = lambda v: round(v, 2) + 0.0                     # + 0.0: never "-0.00"
    return {
        "year": year, "start": start, "end": end, "finished": finished, "prepared": today.isoformat(),
        "is_partnership": company["is_partnership"], "business_type": company["business_type"],
        "nature": company["nature"], "address": company["address"], "name": company["name"],
        "gross_sales": r(pl["gross_sales"]), "returns": r(pl["returns"]), "sales": r(pl["turnover"]),
        "other_income": income, "expenses": expenses, "total_expenses": r(total_expenses), "profit": r(profit),
        "total_income": r(pl["turnover"] + total_income),
        "fixed_assets": r(fixed), "debtors": r(bs["debtors"]), "cash": r(bs["cash"]), "total_assets": r(assets),
        "creditors": r(bs["creditors"]), "loans": r(bs["loans"]), "total_liabilities": r(bs["creditors"] + bs["loans"]),
        "opening": r(opening), "capital_in": r(capital_in), "drawings": r(drawings), "adjustment": r(adjustment),
        "equity": r(equity),
    }
