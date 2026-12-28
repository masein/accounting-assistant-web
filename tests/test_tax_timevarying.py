"""Time-varying & multi-jurisdiction tax (test plan §7.3, §7.6).

Extends the PR-2 VAT engine: effective-dated rate selection across a change
date, tax treatments (zero-rated / exempt / reverse-charge), and tax-summary
bucketing — on UK + Iran seeds, all double-entry balanced. Single-rate
invoices must still behave exactly as before (regression).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.invoices import create_invoice
from app.db.base import Base
from app.db.seed import SEED_ACCOUNTS, UK_SEED_ACCOUNTS, _parent_code_ir, _parent_code_uk
from app.models.account import Account
from app.models.invoice import Invoice
from app.models.transaction import TransactionLine
from app.schemas.invoice import InvoiceCreate, InvoiceItemCreate
from app.services.locale_service import set_reporting_locale
from app.services.tax_rate_service import seed_tax_rates, tax_rate_for
from app.services.tax_service import compute_tax_summary


def _make_session(chart, parent_fn, locale: str) -> Session:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def _fk(conn, _rec):  # pragma: no cover
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    by_code: dict[str, Account] = {}
    for code, name, level in chart:
        acc = Account(code=code, name=name, level=level)
        db.add(acc)
        by_code[code] = acc
    db.flush()
    for code, _n, _l in chart:
        p = parent_fn(code)
        if p and p in by_code:
            by_code[code].parent_id = by_code[p].id
    set_reporting_locale(db, locale)
    db.commit()
    seed_tax_rates(db)
    return db


@pytest.fixture
def uk():
    db = _make_session(UK_SEED_ACCOUNTS, _parent_code_uk, "uk")
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def ir():
    db = _make_session(SEED_ACCOUNTS, _parent_code_ir, "ir")
    try:
        yield db
    finally:
        db.close()


def _item(name="Widget", qty=1, price=1000, **kw):
    return InvoiceItemCreate(product_name=name, quantity=qty, unit_price=price, **kw)


def _invoice(db, *, issue_date, items, kind="sales", number="INV-1"):
    return create_invoice(InvoiceCreate(
        number=number, kind=kind, issue_date=issue_date, due_date=issue_date,
        amount=0, currency="GBP", items=items,
    ), db)


def _line_for(db, inv_id, code: str) -> tuple[int, int]:
    from uuid import UUID
    acc = db.execute(select(Account).where(Account.code == code)).scalar_one()
    inv_txn = db.execute(
        select(TransactionLine).where(TransactionLine.account_id == acc.id)
    ).scalars().all()
    return sum(li.debit for li in inv_txn), sum(li.credit for li in inv_txn)


# ─── 1. Effective-dated rate selection (§7.6) ──────────────────────────

def test_uk_rate_resolver_across_change_date(uk):
    # UK standard: 17.5% until 2011-01-03, 20% from 2011-01-04.
    assert tax_rate_for(uk, "UK_VAT_STANDARD", date(2010, 6, 1)) == 17.5
    assert tax_rate_for(uk, "UK_VAT_STANDARD", date(2011, 1, 3)) == 17.5
    assert tax_rate_for(uk, "UK_VAT_STANDARD", date(2011, 1, 4)) == 20.0
    assert tax_rate_for(uk, "UK_VAT_STANDARD", date(2020, 1, 1)) == 20.0


def test_ir_rate_resolver_across_change_date(ir):
    assert tax_rate_for(ir, "IR_VAT_STANDARD", date(2018, 1, 1)) == 8.0
    assert tax_rate_for(ir, "IR_VAT_STANDARD", date(2019, 3, 21)) == 9.0
    # 10% from 1 Farvardin 1403 (2024-03-20); 9% through 1402/12/29 (deep browser test, 2026-10-02, #15)
    assert tax_rate_for(ir, "IR_VAT_STANDARD", date(2024, 3, 19)) == 9.0
    assert tax_rate_for(ir, "IR_VAT_STANDARD", date(2024, 3, 20)) == 10.0
    assert tax_rate_for(ir, "IR_VAT_STANDARD", date(2026, 10, 2)) == 10.0


def test_a_1405_invoice_charges_ten_percent(ir):
    inv = create_invoice(InvoiceCreate(
        number="IR-1405", kind="sales", issue_date=date(2026, 9, 23), due_date=date(2026, 10, 23),
        amount=0, currency="IRR", items=[_item(price=1_000_000, tax_code="IR_VAT_STANDARD")],
    ), ir)
    assert float(inv.items[0].tax_rate) == 10.0
    assert inv.amount == 1_100_000


def test_the_seed_closes_the_old_open_rate_once_and_leaves_a_companys_own_alone(ir):
    """A database seeded before the 10% had 9% open-ended: the next start closes
    it on 1402/12/29 and adds 10%; a second start changes nothing. A rate the
    company edited itself isn't touched."""
    from app.models.tax_rate import TaxRate
    nine = ir.execute(select(TaxRate).where(TaxRate.code == "IR_VAT_STANDARD", TaxRate.rate == 9.0)).scalars().one()
    ten = ir.execute(select(TaxRate).where(TaxRate.code == "IR_VAT_STANDARD", TaxRate.rate == 10.0)).scalars().one()
    nine.effective_to = None                        # as the old seed left it
    ir.delete(ten)
    ir.commit()
    assert seed_tax_rates(ir) == 2                  # closed one, added one
    assert nine.effective_to == date(2024, 3, 19)
    assert seed_tax_rates(ir) == 0
    nine.effective_to, nine.rate = None, 9.5        # the company's own edit
    ir.commit()
    seed_tax_rates(ir)
    assert nine.effective_to is None and float(nine.rate) == 9.5


def test_invoice_before_change_uses_old_rate(uk):
    inv = _invoice(uk, issue_date=date(2010, 6, 1),
                   items=[_item(price=1000, tax_code="UK_VAT_STANDARD")])
    it = inv.items[0]
    assert float(it.tax_rate) == 17.5
    # amount = 1000 + 17.5% = 1175
    assert inv.amount == 1175


def test_invoice_after_change_uses_new_rate(uk):
    inv = _invoice(uk, issue_date=date(2012, 6, 1),
                   items=[_item(price=1000, tax_code="UK_VAT_STANDARD")])
    assert float(inv.items[0].tax_rate) == 20.0
    assert inv.amount == 1200


def test_same_code_same_day_consistent(uk):
    a = _invoice(uk, issue_date=date(2012, 6, 1), number="INV-A",
                 items=[_item(price=500, tax_code="UK_VAT_STANDARD")])
    b = _invoice(uk, issue_date=date(2012, 6, 1), number="INV-B",
                 items=[_item(price=500, tax_code="UK_VAT_STANDARD")])
    assert float(a.items[0].tax_rate) == float(b.items[0].tax_rate) == 20.0


# ─── 2. Treatments (§7.3) ──────────────────────────────────────────────

def test_zero_rated_export_charges_no_output_tax(uk):
    inv = _invoice(uk, issue_date=date(2012, 6, 1),
                   items=[_item(price=1000, tax_code="UK_VAT_STANDARD", tax_treatment="zero_rated")])
    assert inv.amount == 1000                      # no VAT added
    assert inv.items[0].taxable is False
    assert inv.items[0].tax_treatment == "zero_rated"
    # No output VAT posted (2200).
    assert _line_for(uk, inv.id, "2200") == (0, 0)


def test_exempt_charges_no_output_tax(uk):
    inv = _invoice(uk, issue_date=date(2012, 6, 1),
                   items=[_item(price=1000, tax_treatment="exempt", tax_rate=20)])
    assert inv.amount == 1000
    assert _line_for(uk, inv.id, "2200") == (0, 0)


def test_reverse_charge_nets_to_zero_and_flagged(uk):
    inv = _invoice(uk, issue_date=date(2012, 6, 1),
                   items=[_item(price=1000, tax_code="UK_VAT_STANDARD", tax_treatment="reverse_charge")])
    # Customer self-accounts: no VAT added to the invoice, none posted.
    assert inv.amount == 1000
    assert _line_for(uk, inv.id, "2200") == (0, 0)
    summary = compute_tax_summary(uk, date(2012, 1, 1), date(2012, 12, 31))
    assert summary["output_tax"] == 0              # nothing in net
    assert summary["reverse_charge_notional"] == 200   # 20% of 1000, labelled
    rc = summary["by_treatment"]["reverse_charge"]
    assert rc["output"] == 200 and rc["input"] == 200  # nets to zero


# ─── 3. Tax-summary bucketing by rate (§7.6) ───────────────────────────

def test_tax_summary_buckets_by_period_rate(uk):
    _invoice(uk, issue_date=date(2010, 6, 1), number="OLD",
             items=[_item(price=1000, tax_code="UK_VAT_STANDARD")])   # 17.5% → 175
    _invoice(uk, issue_date=date(2012, 6, 1), number="NEW",
             items=[_item(price=1000, tax_code="UK_VAT_STANDARD")])   # 20% → 200
    summary = compute_tax_summary(uk, date(2010, 1, 1), date(2013, 12, 31))
    assert summary["output_tax"] == 375
    assert summary["by_rate"]["17.5"]["output"] == 175
    assert summary["by_rate"]["20"]["output"] == 200
    assert set(summary["rates"]) == {17.5, 20.0}


# ─── 4. Regression: single-rate invoice unchanged ──────────────────────

def test_single_rate_invoice_unchanged(uk):
    inv = _invoice(uk, issue_date=date(2024, 6, 1),
                   items=[_item(price=1000, tax_rate=20)])           # explicit rate, no code
    assert inv.amount == 1200
    assert inv.items[0].taxable is True
    assert inv.items[0].tax_treatment == "standard"
    summary = compute_tax_summary(uk, date(2024, 1, 1), date(2024, 12, 31))
    assert summary["output_tax"] == 200
    assert "caveat" in summary and summary["caveat"]


def test_ir_invoice_effective_rate(ir):
    inv = create_invoice(InvoiceCreate(
        number="IR-1", kind="sales", issue_date=date(2020, 6, 1), due_date=date(2020, 6, 1),
        amount=0, currency="IRR", items=[_item(price=1_000_000, tax_code="IR_VAT_STANDARD")],
    ), ir)
    assert float(inv.items[0].tax_rate) == 9.0
    assert inv.amount == 1_090_000


# ─── 5. Only the company's own country's rates and treatments (#1) ──────

def _rejected(db, **kw) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        _invoice(db, **kw)
    assert e.value.status_code == 422
    db.rollback()
    return e.value


@pytest.mark.parametrize("rate", [15, 17.5, 8])
def test_uk_rejects_rates_not_in_force(uk, rate):
    err = _rejected(uk, issue_date=date(2026, 11, 10), items=[_item(price=100, tax_rate=rate)])
    assert "20, 5, 0" in err.detail


@pytest.mark.parametrize("rate,vat", [(20, 20), (5, 5), (0, 0)])
def test_uk_accepts_its_rates(uk, rate, vat):
    inv = _invoice(uk, issue_date=date(2026, 11, 10), items=[_item(price=100, tax_rate=rate)])
    assert inv.amount == 100 + vat


def test_uk_historical_rate_valid_on_its_date(uk):
    inv = _invoice(uk, issue_date=date(2010, 6, 1), items=[_item(price=1000, tax_rate=17.5)])
    assert inv.amount == 1175
    _rejected(uk, issue_date=date(2010, 6, 1), number="INV-2", items=[_item(price=1000, tax_rate=20)])


def test_uk_reverse_charge_still_allowed(uk):
    inv = _invoice(uk, issue_date=date(2026, 11, 10),
                   items=[_item(price=100, tax_rate=20, tax_treatment="reverse_charge")])
    assert inv.amount == 100


def _ir_invoice(db, items, number="IR-9", status="issued"):
    return create_invoice(InvoiceCreate(
        number=number, kind="sales", issue_date=date(2026, 11, 20), due_date=date(2026, 12, 30),
        amount=0, currency="IRR", items=items, status=status,
    ), db)


def test_ir_rejects_rate_20(ir):
    with pytest.raises(HTTPException) as e:
        _ir_invoice(ir, [_item(price=100, tax_rate=20)])
    assert e.value.status_code == 422
    assert "10, 0" in e.value.detail


def test_ir_rejects_reverse_charge(ir):
    with pytest.raises(HTTPException) as e:
        _ir_invoice(ir, [_item(price=100, tax_rate=10, tax_treatment="reverse_charge")])
    assert e.value.status_code == 422
    assert e.value.detail == "Reverse charge doesn't apply in Iran."


def test_ir_accepts_its_rates_and_treatments(ir):
    inv = _ir_invoice(ir, [_item(price=100, tax_rate=10), _item(price=100, tax_rate=0, tax_treatment="exempt"),
                           _item(price=100, tax_rate=0, tax_treatment="zero_rated")])
    assert inv.amount == 310


def test_ir_update_rejects_rate_20(ir):
    from app.api.invoices import update_invoice
    from app.schemas.invoice import InvoiceUpdate
    inv = _ir_invoice(ir, [_item(price=100, tax_rate=10)], status="draft")
    with pytest.raises(HTTPException) as e:
        update_invoice(inv.id, InvoiceUpdate(items=[_item(price=100, tax_rate=20)]), ir)
    assert e.value.status_code == 422


def test_unknown_treatment_rejected_not_standard():
    with pytest.raises(ValidationError):
        _item(tax_treatment="bogus")
    assert _item(tax_treatment=" Zero_Rated ").tax_treatment == "zero_rated"


def test_country_tax_messages_translated():
    from app.core.messages import LANGS, localize_detail
    for msg in ("VAT rate 15% isn't valid in the UK on the invoice date. Valid rates (%): 20, 5, 0.",
                "Reverse charge doesn't apply in Iran."):
        for lang in LANGS:
            assert localize_detail(msg, lang) != msg
    assert "المملكة المتحدة" in localize_detail(
        "VAT rate 15% isn't valid in the UK on the invoice date. Valid rates (%): 20, 5, 0.", "ar")
    assert "إيران" in localize_detail("Reverse charge doesn't apply in Iran.", "ar")


# ─── 6. The tax code decides the rate, not a stale tax_rate (#93) ──────

@pytest.mark.parametrize("code,stale,vat", [("UK_VAT_ZERO", 20, 0), ("UK_VAT_REDUCED", 20, 5),
                                            ("UK_VAT_STANDARD", 5, 20)])
def test_uk_tax_code_wins_over_a_stale_rate(uk, code, stale, vat):
    """The form switched UK_VAT_STANDARD → UK_VAT_ZERO but sent the old 20%:
    VAT £20.00 was charged on a zero-rated line and reached box 1."""
    inv = _invoice(uk, issue_date=date(2026, 11, 20),
                   items=[_item(price=100, tax_code=code, tax_rate=stale)])
    assert inv.amount == 100 + vat
    assert float(inv.items[0].tax_rate) == float(vat)
    assert inv.items[0].tax_code == code


def test_ir_update_to_zero_code_drops_the_old_rate(ir):
    from app.api.invoices import update_invoice
    from app.schemas.invoice import InvoiceUpdate
    inv = _ir_invoice(ir, [_item(price=1_000_000, tax_code="IR_VAT_STANDARD", tax_rate=10)], status="draft")
    assert inv.amount == 1_100_000
    out = update_invoice(inv.id, InvoiceUpdate(
        items=[_item(price=1_000_000, tax_code="IR_VAT_ZERO", tax_rate=10)]), ir)
    assert out.amount == 1_000_000
    assert float(out.items[0].tax_rate) == 0.0


def test_unknown_tax_code_keeps_the_given_rate(uk):
    err = _rejected(uk, issue_date=date(2026, 11, 20), items=[_item(price=100, tax_code="OWN_CODE", tax_rate=20)])
    # refused, not billed at the given 20% (#179)
    assert uk.query(Invoice).count() == 0
    assert err.detail == "Tax code OWN_CODE doesn't belong to the UK."


def test_invoice_form_sets_a_zero_rate_from_the_code():
    """The line's rate box took the code's rate only ``if (rate)``, so a 0% code
    never replaced the 20% left by the previous one (#93)."""
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "app/static/js/08-entities-invoices.js").read_text(encoding="utf-8")
    assert "if (rate != null) row.querySelector('.il-rate').value = rate;" in js
    assert "if (rate) row.querySelector('.il-rate').value = rate;" not in js


# ─── 6. A standard line sent with no code and no rate (#122) ───────────

@pytest.mark.parametrize("on,rate,total", [(date(2026, 11, 10), 20, 120), (date(2010, 6, 1), 17.5, Decimal("117.5"))])
def test_uk_standard_line_without_rate_takes_the_standard_rate(uk, on, rate, total):
    # ns-oracle invoice --country GB --line 1x100@standard → VAT 20.00, total 120.00
    inv = _invoice(uk, issue_date=on, items=[_item(price=100, tax_treatment="standard")])
    assert inv.amount == total
    assert float(inv.items[0].tax_rate) == rate
    assert inv.items[0].tax_code == "UK_VAT_STANDARD"


def test_ir_standard_line_without_rate_takes_the_standard_rate(ir):
    inv = create_invoice(InvoiceCreate(
        number="IR-122", kind="sales", issue_date=date(2026, 11, 10), due_date=date(2026, 11, 10),
        amount=0, currency="IRR", items=[_item(price=1_000_000)],
    ), ir)
    assert float(inv.items[0].tax_rate) == 10.0
    assert inv.amount == 1_100_000


@pytest.mark.parametrize("kw", [{"tax_treatment": "zero_rated"}, {"tax_treatment": "exempt"},
                                {"taxable": False}, {"tax_rate": 0}])
def test_uk_line_without_rate_not_standard_or_zero_sent_charges_none(uk, kw):
    inv = _invoice(uk, issue_date=date(2026, 11, 10), items=[_item(price=100, **kw)])
    assert inv.amount == 100


def test_invoice_form_defaults_a_new_line_to_the_standard_code():
    """A new line in the form was 'Manual rate' at 0%, so a standard-rated sale
    billed no VAT (#122)."""
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "app/static/js/08-entities-invoices.js").read_text(encoding="utf-8")
    assert "ownJurisdiction() + '_VAT_STANDARD'" in js
    # an Exempt/Zero-rated line picked before the codes load keeps no standard code
    assert "(treat && treat.value !== 'standard')" in js
    forms = (Path(__file__).resolve().parents[1] / "app/static/js/10-forms-fx-bank.js").read_text(encoding="utf-8")
    assert "invApplyStandardCode" in forms


def test_single_amount_form_defaults_to_the_standard_code():
    """The single-amount form was 'Manual rate' at 0% with treatment Standard,
    so it sent no line and the invoice billed no VAT (#122)."""
    from pathlib import Path
    forms = (Path(__file__).resolve().parents[1] / "app/static/js/10-forms-fx-bank.js").read_text(encoding="utf-8")
    loader = forms[forms.index("async function loadTaxRates"):forms.index("async function autofillInvoiceTaxRate")]
    assert "invApplySimpleStandardCode();" in loader
    helper = forms[forms.index("function invApplySimpleStandardCode"):]
    assert "ownJurisdiction() + '_VAT_STANDARD'" in helper
    # only while still standard-rated, and never over a code the user picked (Manual rate included)
    assert "treat.value !== 'standard'" in helper and "sel.dataset.userSet === '1'" in helper
    assert "e.target.dataset.userSet = '1'" in forms


def test_a_rate_typed_over_an_automatic_code_clears_it():
    """A code bills its own rate (#93), so a rate typed over the standard code
    the form set for the user would show one VAT figure and bill another. The
    typed rate puts the code back to Manual rate (#122). The browser test
    tests_e2e/test_invoice_form_totals.py drives this in a real form."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app/static/js"
    inv = (root / "08-entities-invoices.js").read_text(encoding="utf-8")
    rows = inv[inv.index("addEventListener('input', (e) => {\n      const row = e.target.classList.contains('il-rate')"):]
    rows = rows[:rows.index("});")]
    assert "row.dataset.autoCode !== '1'" in rows and "row.querySelector('.il-code').value = ''" in rows
    forms = (root / "10-forms-fx-bank.js").read_text(encoding="utf-8")
    single = forms[forms.index("getElementById('inv-tax-rate').addEventListener('input'"):]
    single = single[:single.index("});")]
    assert "sel.dataset.autoCode !== '1'" in single and "sel.value = ''" in single
