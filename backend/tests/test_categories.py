"""The bot, the API, the dashboard and the tax reports agree on categories."""
import pathlib
import re

import borang_b
import companies
import gemini_parser
import receipts
import storage
import tax

NAME = "Software Subscription"


def test_software_subscription_everywhere():
    for key in storage.COMPANY_KEYS:
        with storage.use_company(key):
            storage.init_db()
            receipts.init_db()
            borang_b.init_db()
            tid = storage.insert_transaction("2051-01-05", "Hosting", "out", NAME, 120)
            assert storage.category_code(NAME, "out") == "6014"
            others = dict(next(items for label, _, items in tax.form_b_worksheet(2051)["pl"]["expense_lines"]
                               if label == tax.OTHER_EXPENSES))
            assert others[NAME] == 120                      # deducted, under Other expenses
            assert tid in [t["id"] for t in receipts.missing(2051)]
    companies.init_db()
    assert NAME in storage.CATEGORY_CHOICES and gemini_parser.EXTRACTION_PROMPT.count(NAME) == 2


def test_dashboard_codes_match_the_server():
    html = (pathlib.Path(__file__).resolve().parents[2] / "frontend" / "dashboard.html").read_text()
    block = re.search(r"knownExpenseCodes\s*=\s*\{(.*?)\}", html, re.S).group(1)
    page = dict(re.findall(r"'([^']+)'\s*:\s*'(\d+)'", block))
    assert page[NAME] == "6014"
    assert {k: v for k, v in page.items() if storage.KNOWN_EXPENSE_CODES.get(k) != v} == {}


def test_bot_prompt_covers_foreign_receipts_and_our_tools():
    prompt = gemini_parser.EXTRACTION_PROMPT
    assert "Zoom" in prompt and "Claude" in prompt and "Never convert" in prompt
