"""The server is the only authority on a UK company's tax codes (#179; #1, #82, #113, #147).

A GB invoice line takes only a UK code in force on the invoice date: another
country's code or an unknown one is refused, not billed at a guess. The seeded
standard rate has HMRC's 15% from 1 Dec 2008 to 31 Dec 2009, and GB domestic
electricity has its own temporary zero-rated code (Revenue and Customs Brief 10
(2026)), whose end date is data in the seed.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.messages import localize_detail
from app.db.seed import UK_SEED_ACCOUNTS, _parent_code_uk
from app.models.invoice import Invoice
from app.models.tax_rate import TaxRate
from app.services.tax_rate_service import _SEED_RATES, seed_tax_rates, tax_rate_for
from app.services.tax_service import compute_tax_summary
from app.services.uk_mtd.periods import VatPeriod
from app.services.uk_mtd.vat import vat_return
from tests.test_tax_timevarying import _invoice, _item, _make_session

ELEC = "UK_VAT_ZERO_DOMESTIC_ELECTRICITY"


@pytest.fixture
def uk():
    db = _make_session(UK_SEED_ACCOUNTS, _parent_code_uk, "uk")
    try:
        yield db
    finally:
        db.close()


def _rejected(db, issue_date, items) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        _invoice(db, issue_date=issue_date, items=items)
    assert e.value.status_code == 422
    db.rollback()
    assert db.execute(select(func.count()).select_from(Invoice)).scalar_one() == 0   # nothing created
    return e.value


def _ar(detail: str) -> str:
    return localize_detail(detail, "ar").replace("⁨", "").replace("⁩", "")   # less the bidi isolates


# ─── 1. Another country's code, or an unknown one, is refused ──────────

@pytest.mark.parametrize("code", ["OM_VAT_STANDARD", "AE_VAT_STANDARD", "IR_VAT_STANDARD", "UK_VAT_NOSUCHCODE"])
def test_gb_rejects_other_countries_and_unknown_codes(uk, code):
    err = _rejected(uk, date(2026, 11, 15), [_item(price="100.00", tax_code=code)])
    assert err.detail == f"Tax code {code} doesn't belong to the UK."
    assert _ar(err.detail) == f"رمز الضريبة {code} لا يخص المملكة المتحدة."


def test_gb_unknown_code_with_a_rate_is_not_billed_at_it(uk):
    _rejected(uk, date(2026, 11, 15), [_item(price="100.00", tax_code="UK_VAT_NOSUCHCODE", tax_rate=0)])


# ─── 2. The standard rate's history: 15% until 31 Dec 2009 (#82) ───────

@pytest.mark.parametrize("on,vat", [(date(2008, 12, 1), "15.00"), (date(2009, 6, 1), "15.00"),
                                    (date(2009, 12, 31), "15.00"), (date(2010, 1, 1), "17.50"),
                                    (date(2010, 6, 1), "17.50"), (date(2011, 1, 3), "17.50"),
                                    (date(2011, 1, 4), "20.00"), (date(2026, 6, 1), "20.00")])
def test_gb_standard_rate_on_100_net(uk, on, vat):
    inv = _invoice(uk, issue_date=on, items=[_item(price="100.00", tax_code="UK_VAT_STANDARD")])
    assert Decimal(str(inv.amount)) - Decimal("100.00") == Decimal(vat)


def test_gb_standard_rate_not_in_force_before_the_seeded_history(uk):
    err = _rejected(uk, date(2008, 11, 30), [_item(price="100.00", tax_code="UK_VAT_STANDARD")])
    assert err.detail == "Tax code UK_VAT_STANDARD isn't in force in the UK on the invoice date."


def _old_seed(db):
    """The database as the old seed left it: 17.5% from 1 Dec 2008 to 3 Jan 2011."""
    rows = db.execute(select(TaxRate).where(TaxRate.code == "UK_VAT_STANDARD",
                                            TaxRate.effective_from < date(2011, 1, 4))).scalars().all()
    first = next(r for r in rows if r.effective_from == date(2008, 12, 1))
    for r in rows:
        if r is not first:
            db.delete(r)
    first.rate, first.effective_to = 17.5, date(2011, 1, 3)
    db.commit()
    return first


def test_the_seed_corrects_the_old_17_5_row_once(uk):
    first = _old_seed(uk)
    assert tax_rate_for(uk, "UK_VAT_STANDARD", date(2009, 6, 1)) == 17.5
    assert seed_tax_rates(uk) == 2                  # corrected one, added one
    assert float(first.rate) == 15.0 and first.effective_to == date(2009, 12, 31)
    assert tax_rate_for(uk, "UK_VAT_STANDARD", date(2009, 6, 1)) == 15.0
    assert tax_rate_for(uk, "UK_VAT_STANDARD", date(2010, 6, 1)) == 17.5
    assert seed_tax_rates(uk) == 0                  # idempotent
    rows = uk.execute(select(TaxRate).where(TaxRate.code == "UK_VAT_STANDARD")
                      .order_by(TaxRate.effective_from)).scalars().all()
    assert [(float(r.rate), r.effective_from, r.effective_to) for r in rows] == [
        (15.0, date(2008, 12, 1), date(2009, 12, 31)),
        (17.5, date(2010, 1, 1), date(2011, 1, 3)),
        (20.0, date(2011, 1, 4), None)]


@pytest.mark.parametrize("rate,to", [(16.0, date(2011, 1, 3)), (17.5, date(2010, 6, 30))])
def test_the_seed_leaves_a_company_edited_row_alone(uk, rate, to):
    first = _old_seed(uk)
    first.rate, first.effective_to = rate, to       # the company's own edit
    uk.commit()
    seed_tax_rates(uk)
    assert float(first.rate) == rate and first.effective_to == to


# ─── 3. GB domestic electricity: temporary zero rate ───────────────────

def _elec_seed():
    rows = [r for r in _SEED_RATES if r[0] == ELEC]
    assert len(rows) == 1
    return rows[0]


def test_electricity_code_is_seeded_for_the_brief_10_window():
    code, juris, _desc, rate, eff_from, eff_to = _elec_seed()
    assert (juris, rate, eff_from) == ("UK", 0.0, "2026-10-01")
    assert eff_to == "2027-03-31"                   # HMRC Brief 10 (2026); change here and in the seed only


def test_electricity_in_force_through_its_seeded_window(uk):
    _c, _j, _d, _r, eff_from, eff_to = _elec_seed()
    start, end = date.fromisoformat(eff_from), date.fromisoformat(eff_to)
    for on in (start, end):
        assert tax_rate_for(uk, ELEC, on) == 0.0
    for on in (start - timedelta(days=1), end + timedelta(days=1)):
        assert tax_rate_for(uk, ELEC, on) is None


def test_electricity_line_is_zero_rated_and_in_box_6(uk):
    inv = _invoice(uk, issue_date=date(2026, 11, 15), items=[_item(price="100.00", tax_code=ELEC)])
    assert Decimal(str(inv.amount)) == Decimal("100.00")
    assert inv.items[0].tax_treatment == "zero_rated"
    assert inv.items[0].taxable is False
    s = compute_tax_summary(uk, date(2026, 11, 1), date(2026, 11, 30))
    assert Decimal(str(s["output_tax"])) == 0
    assert Decimal(str(s["by_treatment"]["zero_rated"]["base"])) == Decimal("100.00")
    r = vat_return(uk, VatPeriod(date(2026, 10, 1), date(2026, 12, 31)), currency="GBP")
    assert r["boxes"]["1"] == 0 and r["boxes"]["6"] == 100


def test_electricity_even_with_a_stale_rate_or_treatment_sent(uk):
    inv = _invoice(uk, issue_date=date(2026, 11, 15),
                   items=[_item(price="100.00", tax_code=ELEC, tax_rate=5, tax_treatment="standard")])
    assert Decimal(str(inv.amount)) == Decimal("100.00")
    assert inv.items[0].tax_treatment == "zero_rated"


def test_electricity_after_its_end_is_not_in_force(uk):
    err = _rejected(uk, date(2027, 4, 1), [_item(price="100.00", tax_code=ELEC)])
    assert err.detail == f"Tax code {ELEC} isn't in force in the UK on the invoice date."
    assert _ar(err.detail) == f"رمز الضريبة {ELEC} غير سارٍ في المملكة المتحدة في تاريخ الفاتورة."
