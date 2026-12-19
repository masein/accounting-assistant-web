"""One money formatter (#143): Python fmt_amount/fmt_money write tests/fixtures/money_format_cases.json;
tests_e2e/test_money_format_parity.py holds js/02b-money.js to it in a browser (the gate has no JS engine)."""
import json
import re
from pathlib import Path

from app.services.documents.formatting import (CURRENCY_SYMBOL, _LEADING_SYMBOLS, fmt_amount, fmt_money, is_rtl,
                                              persian_digits)

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app/static/js"
CASES = json.loads((ROOT / "tests/fixtures/money_format_cases.json").read_text(encoding="utf-8"))
LRI, PDI = "⁦", "⁩"


def test_fmt_amount_writes_the_shared_table():
    assert len(CASES) >= 20 and {c["locale"] for c in CASES} == {"en", "ar", "fa"}
    assert {c["currency"] for c in CASES} >= {"GBP", "OMR", "AED", "IRR"} and any(c["amount"] == 0 for c in CASES)
    # with its symbol too: the UAE and the rial in every language, where the documents and screens differed
    want = {(ccy, loc) for ccy in ("AED", "IRR") for loc in ("en", "ar", "fa")}
    assert {(c["currency"], c["locale"]) for c in CASES if c.get("symbol")} >= want
    got = [(fmt_money if c.get("symbol") else fmt_amount)(c["amount"], c["currency"], c["locale"]) for c in CASES]
    assert got == [c["expected"] for c in CASES]


def test_the_screens_and_the_documents_share_places_and_symbols():
    from app.core.money import _EXPONENTS
    src = (JS / "02b-money.js").read_text(encoding="utf-8")
    block = re.search(r"const EXPONENTS = \{(.*?)\};", src, re.S).group(1)
    assert {k: int(v) for k, v in re.findall(r"([A-Z]{3}): (\d)", block)} == _EXPONENTS
    block = re.search(r"const SYMBOLS = \{(.*?)\};", src, re.S).group(1)
    assert dict(re.findall(r"([A-Z]{3}): '([^']*)'", block)) == CURRENCY_SYMBOL
    assert tuple(re.findall(r"'([^']*)'", re.search(r"const LEADING = \[(.*?)\];", src).group(1))) == _LEADING_SYMBOLS


def test_fa_is_persian_and_right_to_left_on_a_document_as_on_a_screen():
    for loc in ("fa", "ir"):
        assert is_rtl(loc) and persian_digits(loc)
        assert fmt_money(-50_000, "IRR", loc) == f"{LRI}−۵۰٬۰۰۰{PDI} ریال"       # the word after, as on screen
        assert fmt_money(-9392, "GBP", loc) == f"{LRI}−£۹٬۳۹۲٫۰۰{PDI}"          # signed_fa's true minus
    assert fmt_amount(-9392, "GBP", "ar") == f"{LRI}-9,392.00{PDI}" and fmt_money(-5, "GBP", "uk") == "-£5.00"
    assert is_rtl("ar") and not persian_digits("ar") and not is_rtl("uk")
    assert fmt_money(1050, "AED", "uk") == "1,050.00 AED"                         # no «د.إ» glued in front


def test_persian_pdfs_and_exports_group_with_the_persian_separator():
    from app.services.reporting.statement_export import _num   # owner's option B: «٬» on screens, PDFs, exports
    assert _num(2_500_000, "fa") == "۲٬۵۰۰٬۰۰۰" and _num(-1_250_000, "fa") == "(۱٬۲۵۰٬۰۰۰)"


# The pages moved onto the shared formatter; other pages follow in later nights.
MIGRATED = ["02b-money.js", "03-ui.js", "05-reports-manager.js", "08-entities-invoices.js",
            "11-time-expenses-payroll.js", "13-companies-products.js"]


def test_no_money_is_rounded_with_toFixed_on_the_migrated_pages():
    # a percentage (x * 100, a '%' on the line) may use toFixed; money goes through formatMoney
    hits = [f"{name}:{i}: {line.strip()}" for name in MIGRATED
            for i, line in enumerate((JS / name).read_text(encoding="utf-8").splitlines(), 1)
            if "toFixed(" in line and not ("* 100" in line or "'%'" in line)]
    assert hits == [], f"format money with formatMoney/formatAmount (js/02b-money.js), not toFixed: {hits}"


def test_the_ceo_and_cfo_pages_show_money_and_runway_through_the_shared_helpers():
    ceo = (JS / "13-companies-products.js").read_text(encoding="utf-8")
    ceo = ceo[ceo.index("async function loadCEOReport"):ceo.index("// Alerts", ceo.index("async function loadCEOReport"))]
    assert "fmtNum(" not in ceo and "formatMoney(k.value, ccy)" in ceo       # pence kept, «£» as elsewhere (#8)
    cfo = (JS / "11-time-expenses-payroll.js").read_text(encoding="utf-8")
    cfo = cfo[cfo.index("async function loadCFOReport"):cfo.index("cfo-narrative")]
    assert "formatKpiValue(k.value, 'months')" in cfo                        # -1 months is «n/a», not «-1 شهر» (#53)
    assert "formatMoney(k.value, k.unit)" in cfo and "formatMoney(data.burn_rate" in cfo
    ui = (JS / "03-ui.js").read_text(encoding="utf-8")
    for fn in ("function formatAmount(", "function formatMoney("):
        assert "MoneyFmt.formatMoney(" in ui[ui.index(fn):ui.index(fn) + 300]
