"""Oman country pack, first slice (#124): an OM company bills Omani VAT codes
only, effective-dated (5% standard, 0% zero, exempt, and the zero-rating of
basic foods and medicines from 1 Oct 2026), its VAT to the baisa (OMR, 3
places, half-up), and its own VAT number is OM + 10 digits.

Expected figures come from ns-oracle (``ns-oracle invoice --country OM --line
1x12.345@standard`` → VAT 0.617, total 12.962)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.api.invoices import create_invoice
from app.schemas.invoice import InvoiceCreate, InvoiceItemCreate
from app.services.fx_service import set_reporting_currency
from app.services.tax_rate_service import LOCALE_JURISDICTION, rates_in_force, tax_rate_for
from app.services.tax_service import compute_tax_summary
from app.db.seed import SEED_ACCOUNTS, _parent_code_ir
from tests.test_tax_timevarying import _make_session


@pytest.fixture
def om():
    db = _make_session(SEED_ACCOUNTS, _parent_code_ir, "om")
    set_reporting_currency(db, "OMR")
    db.commit()
    try:
        yield db
    finally:
        db.close()


def _item(price, **kw):
    return InvoiceItemCreate(product_name="Item", quantity=1, unit_price=price, **kw)


def _invoice(db, issue_date, items, number="OM-1"):
    return create_invoice(InvoiceCreate(
        number=number, kind="sales", issue_date=issue_date, due_date=issue_date,
        amount=0, currency="OMR", items=items,
    ), db)


def _rejected(db, issue_date, items) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        _invoice(db, issue_date, items)
    db.rollback()
    assert e.value.status_code == 422
    return e.value


# ─── the jurisdiction and its effective-dated rates ─────────────────────

def test_om_locale_maps_to_the_om_jurisdiction(om):
    assert LOCALE_JURISDICTION["om"] == "OM"
    assert rates_in_force(om, "OM", date(2026, 12, 1)) == [Decimal(5), Decimal(0)]
    assert rates_in_force(om, "OM", date(2021, 4, 15)) == []          # before VAT in Oman


def test_om_rates_are_effective_dated(om):
    assert tax_rate_for(om, "OM_VAT_STANDARD", date(2021, 4, 16)) == 5.0
    assert tax_rate_for(om, "OM_VAT_ZERO", date(2026, 12, 1)) == 0.0
    assert tax_rate_for(om, "OM_VAT_EXEMPT", date(2026, 12, 1)) == 0.0
    assert tax_rate_for(om, "OM_VAT_ZERO_FOOD_2026", date(2026, 9, 30)) is None
    assert tax_rate_for(om, "OM_VAT_ZERO_FOOD_2026", date(2026, 10, 1)) == 0.0


def test_gb_standard_rate_unchanged(om):
    assert tax_rate_for(om, "UK_VAT_STANDARD", date(2026, 12, 1)) == 20.0


# ─── 3-decimal OMR VAT, half-up ─────────────────────────────────────────

def test_omr_standard_line_vat_to_the_baisa(om):
    inv = _invoice(om, date(2026, 12, 1), [_item("12.345", tax_code="OM_VAT_STANDARD")])
    assert float(inv.items[0].tax_rate) == 5.0
    assert Decimal(str(inv.amount)) == Decimal("12.962")          # 12.345 + 0.617 (0.61725 half-up)
    s = compute_tax_summary(om, date(2026, 12, 1), date(2026, 12, 31))
    assert Decimal(str(s["output_tax"])) == Decimal("0.617")


# ─── only Oman's codes, only when in force ──────────────────────────────

@pytest.mark.parametrize("code", ["UK_VAT_STANDARD", "UK_VAT_ZERO", "IR_VAT_STANDARD", "IR_VAT_ZERO"])
def test_om_rejects_other_countries_codes(om, code):
    err = _rejected(om, date(2026, 12, 1), [_item("10", tax_code=code)])
    assert code in err.detail and "Oman" in err.detail


def test_food_zero_rating_starts_1_october_2026(om):
    food = lambda: [_item("10.500", tax_code="OM_VAT_ZERO_FOOD_2026")]
    err = _rejected(om, date(2026, 9, 30), food())
    assert "OM_VAT_ZERO_FOOD_2026" in err.detail
    inv = _invoice(om, date(2026, 10, 1), food())
    assert Decimal(str(inv.amount)) == Decimal("10.5")
    assert inv.items[0].tax_treatment == "zero_rated" and inv.items[0].taxable is False


def test_exempt_line_is_not_a_taxable_supply(om):
    _invoice(om, date(2026, 12, 1), [_item("100", tax_code="OM_VAT_STANDARD"),
                                     _item("40.250", tax_code="OM_VAT_EXEMPT")])
    s = compute_tax_summary(om, date(2026, 12, 1), date(2026, 12, 31))
    assert Decimal(str(s["output_tax"])) == Decimal(5)
    assert Decimal(str(s["by_treatment"]["exempt"]["base"])) == Decimal("40.25")
    assert Decimal(str(s["by_treatment"]["standard"]["base"])) == Decimal(100)
    assert Decimal(str(s["by_rate"]["5"]["base"])) == Decimal(100)
    assert "0" not in s["by_rate"]


def test_pdf_shows_three_decimal_vat_and_total(om):
    from app.services.documents import render as R
    from app.services.documents import engine as E
    inv = _invoice(om, date(2026, 12, 1), [_item("12.345", tax_code="OM_VAT_STANDARD")])
    captured = {}
    orig = R.render_pdf
    R.render_pdf = lambda ctx, template_name="document.html": captured.setdefault("html", E.render_html(ctx, template_name)) and b""
    try:
        R.render_invoice_pdf(om, inv, None)
    finally:
        R.render_pdf = orig
    assert "0.617" in captured["html"] and "12.962" in captured["html"]


# ─── company: country OM, base OMR, VAT number OM + 10 digits ───────────

def test_owner_can_create_an_om_company(om):
    from app.db.tenant import tenant_bypass
    from app.services.company_service import provision_company
    with tenant_bypass():
        company, user = provision_company(om, name="Muscat Trading LLC", locale="om", base_currency="",
                                          username="muscat_owner", password="Str0ng!Passw0rd-x")
    assert company.locale == "om" and company.base_currency == "OMR"


@pytest.mark.parametrize("vatin,ok", [("OM1100000300", True), (" om1100000300 ", True),
                                      ("OM110000030", False), ("1100000300", False), ("OM11000003000", False)])
def test_om_company_vat_number_format(om, vatin, ok):
    from app.api.company_profile import CompanyProfilePut, put_profile
    if ok:
        assert put_profile(CompanyProfilePut(tax_id=vatin), om)["tax_id"] == "OM1100000300"
    else:
        with pytest.raises(HTTPException) as e:
            put_profile(CompanyProfilePut(tax_id=vatin), om)
        assert e.value.status_code == 422
