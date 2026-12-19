"""One money formatter (#143): js/02b-money.js formatMoney in a blank page and Python fmt_amount/fmt_money give the
same strings for tests/fixtures/money_format_cases.json (here: the gate's test image has no JavaScript engine)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "tests/fixtures/money_format_cases.json").read_text(encoding="utf-8"))
LRI, PDI = "⁦", "⁩"
RUN = "([cs, o]) => cs.map(c => MoneyFmt.formatMoney(c.amount, c.currency, c.locale, c.symbol ? {...o, symbol: true} : o))"


@pytest.fixture()
def money(browser):
    page = browser.new_page()
    page.goto("about:blank")
    page.add_script_tag(content=(ROOT / "app/static/js/02b-money.js").read_text(encoding="utf-8"))
    yield lambda cases, opts=None: page.evaluate(RUN, [cases, opts or {}])
    page.close()


def test_formatMoney_and_fmt_amount_give_identical_strings(money):
    from app.services.documents.formatting import fmt_amount, fmt_money
    python = [(fmt_money if c.get("symbol") else fmt_amount)(c["amount"], c["currency"], c["locale"]) for c in CASES]
    assert money(CASES) == python == [c["expected"] for c in CASES]


def test_formatMoney_symbol_sign_and_no_amount(money):
    cases = [{"amount": a, "currency": "GBP", "locale": "en"} for a in (None, "", 1234.5)]
    assert money(cases, {"symbol": True}) == ["—", "—", "£1,234.50"]
    assert money(cases[2:], {"sign": "always"}) == ["+1,234.50"]
    assert money([{"amount": -1, "currency": "GBP", "locale": "ar"}], {"sentinel": -1}) == ["—"]
    assert money([{"amount": 0.125, "currency": "GBP", "locale": "en"}], {"maxPlaces": 4}) == ["0.125"]


def test_a_csv_cell_loses_the_isolate_round_a_negative_amount(browser):
    # _exportTableFromEl writes an ar/fa cell through latinDigits: «⁦-1,234.00⁩» and «−» were text to a spreadsheet
    src = (ROOT / "app/static/js/01-core.js").read_text(encoding="utf-8")
    fn = re.search(r"const _FA_DIGITS = .*;", src)[0] + re.search(r"function latinDigits\(s\) \{[\s\S]*?\n    \}", src)[0]
    page = browser.new_page()
    cells = [f"{LRI}-1,234.00{PDI}", f"{LRI}−۱٬۲۳۴٫۰۰{PDI}", f"{LRI}-£9,392.00{PDI}", "۱٬۲۳۴٬۵۶۷"]
    out = page.evaluate(f"(cells) => {{ {fn}; return cells.map(latinDigits); }}", cells)
    page.close()
    assert out == ["-1,234.00", "-1,234.00", "-£9,392.00", "1,234,567"]
