"""UAE country pack, first slice (#141): an AE company bills the UAE's own VAT
codes only, effective-dated from 1 Jan 2018 (5% standard, 0% zero, exempt,
reverse charge), in AED to 2 places, on Asia/Dubai time, and its own and its
parties' VAT numbers are 15-digit TRNs.

Expected figures come from ns-oracle (``ns-oracle invoice --country AE --line
1x1000.00@standard`` → VAT 50.00, total 1050.00; ``ns-oracle taxid --country AE
100123456700003`` → valid)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.api.invoices import create_invoice
from app.core.messages import localize_detail
from app.schemas.invoice import InvoiceCreate, InvoiceItemCreate
from app.services.fx_service import set_reporting_currency
from app.services.tax_rate_service import LOCALE_JURISDICTION, rates_in_force, tax_rate_for
from app.services.tax_service import compute_tax_summary
from app.db.seed import SEED_ACCOUNTS, _parent_code_ir
from tests.test_tax_timevarying import _make_session


@pytest.fixture
def ae():
    db = _make_session(SEED_ACCOUNTS, _parent_code_ir, "ae")
    set_reporting_currency(db, "AED")
    db.commit()
    try:
        yield db
    finally:
        db.close()


def _item(price, **kw):
    return InvoiceItemCreate(product_name="Item", quantity=1, unit_price=price, **kw)


def _invoice(db, issue_date, items):
    return create_invoice(InvoiceCreate(
        number="AE-1", kind="sales", issue_date=issue_date, due_date=issue_date,
        amount=0, currency="AED", items=items,
    ), db)


def _rejected(db, issue_date, items) -> HTTPException:
    with pytest.raises(HTTPException) as e:
        _invoice(db, issue_date, items)
    db.rollback()
    assert e.value.status_code == 422
    return e.value


def test_ae_locale_maps_to_ae_with_dubai_time(ae):
    from app.services.locale_service import book_timezone, get_display_calendar
    assert LOCALE_JURISDICTION["ae"] == "AE"
    assert book_timezone(ae) == "Asia/Dubai"
    assert get_display_calendar(ae) == "gregorian"
    assert rates_in_force(ae, "AE", date(2026, 12, 1)) == [Decimal(5), Decimal(0)]
    assert rates_in_force(ae, "AE", date(2017, 12, 31)) == []


def test_ae_codes_are_effective_dated(ae):
    for code, rate in [("AE_VAT_STANDARD", 5.0), ("AE_VAT_ZERO", 0.0), ("AE_VAT_EXEMPT", 0.0),
                       ("AE_VAT_REVERSE_CHARGE", 5.0)]:
        assert tax_rate_for(ae, code, date(2018, 1, 1)) == rate
        assert tax_rate_for(ae, code, date(2017, 12, 31)) is None
    assert tax_rate_for(ae, "UK_VAT_STANDARD", date(2026, 12, 1)) == 20.0     # GB unchanged


def test_aed_1000_standard_gives_50_vat(ae):
    inv = _invoice(ae, date(2026, 12, 1), [_item("1000.00", tax_code="AE_VAT_STANDARD")])
    assert float(inv.items[0].tax_rate) == 5.0
    assert Decimal(str(inv.amount)) == Decimal("1050.00")
    s = compute_tax_summary(ae, date(2026, 12, 1), date(2026, 12, 31))
    assert Decimal(str(s["output_tax"])) == Decimal("50.00")


@pytest.mark.parametrize("code", ["UK_VAT_STANDARD", "IR_VAT_STANDARD", "OM_VAT_STANDARD", "XX_NOT_A_CODE"])
def test_ae_rejects_other_countries_and_unknown_codes(ae, code):
    err = _rejected(ae, date(2026, 12, 1), [_item("10.00", tax_code=code)])
    assert err.detail == f"Tax code {code} doesn't belong to the UAE."
    ar = localize_detail(err.detail, "ar").replace("\u2068", "").replace("\u2069", "")   # less the bidi isolates
    assert ar == f"رمز الضريبة {code} لا يخص الإمارات العربية المتحدة."


def test_standard_before_vat_existed_is_refused(ae):
    err = _rejected(ae, date(2017, 12, 31), [_item("10.00", tax_code="AE_VAT_STANDARD")])
    assert "isn't in force in the UAE" in err.detail
    assert localize_detail(err.detail, "es") != err.detail


def test_zero_and_exempt_are_not_standard_supplies(ae):
    _invoice(ae, date(2026, 12, 1), [_item("100.00", tax_code="AE_VAT_STANDARD"),
                                     _item("30.00", tax_code="AE_VAT_ZERO"),
                                     _item("40.25", tax_code="AE_VAT_EXEMPT")])
    s = compute_tax_summary(ae, date(2026, 12, 1), date(2026, 12, 31))
    assert Decimal(str(s["output_tax"])) == Decimal(5)
    assert Decimal(str(s["by_treatment"]["standard"]["base"])) == Decimal(100)
    assert Decimal(str(s["by_treatment"]["zero_rated"]["base"])) == Decimal(30)
    assert Decimal(str(s["by_treatment"]["exempt"]["base"])) == Decimal("40.25")


def test_owner_can_create_an_ae_company(ae):
    from app.db.tenant import tenant_bypass
    from app.services.company_service import provision_company
    with tenant_bypass():
        company, _ = provision_company(ae, name="Dubai Trading LLC", locale="ae", base_currency="",
                                       username="dubai_owner", password="Str0ng!Passw0rd-x")
    assert company.locale == "ae" and company.base_currency == "AED"


BAD_TRNS = ["10012345670000", "1001234567000031", "10012345670000A", "TRN100123456700"]


@pytest.mark.parametrize("trn,ok", [("100123456700003", True), (" 100 1234 5670 0003 ", True)]
                         + [(t, False) for t in BAD_TRNS])
def test_ae_company_trn(ae, trn, ok):
    from app.api.company_profile import CompanyProfilePut, put_profile
    if ok:
        assert put_profile(CompanyProfilePut(tax_id=trn), ae)["tax_id"] == "100123456700003"
    else:
        with pytest.raises(HTTPException) as e:
            put_profile(CompanyProfilePut(tax_id=trn), ae)
        assert e.value.status_code == 422
        assert localize_detail(e.value.detail, "ar") != e.value.detail


@pytest.mark.parametrize("trn,ok", [("100123456700003", True), ("100 123 456 700 003", True)]
                         + [(t, False) for t in BAD_TRNS])
def test_ae_party_trn(ae, trn, ok):
    from app.api.entities import create_entity
    from app.schemas.entity import EntityCreate
    payload = EntityCreate(name="Party " + trn, type="client", tax_id=trn)
    if ok:
        assert create_entity(payload, ae).tax_id == "100123456700003"
    else:
        with pytest.raises(HTTPException) as e:
            create_entity(payload, ae)
        assert e.value.status_code == 422


def test_ae_party_keeps_a_foreign_suppliers_vat_number(ae):
    from app.api.entities import create_entity
    from app.schemas.entity import EntityCreate
    ent = create_entity(EntityCreate(name="London Supplier Ltd", type="supplier", tax_id="GB123456782"), ae)
    assert ent.tax_id == "GB123456782"


@pytest.mark.parametrize("tax_id", ["27AAPFU0939F1ZV", "12-3456789"])
def test_ae_party_keeps_other_countries_tax_ids(ae, tax_id):
    """An Indian GSTIN or a US EIN is not a TRN attempt: kept as typed (reviewer, #141)."""
    from app.api.entities import create_entity, update_entity
    from app.schemas.entity import EntityCreate, EntityUpdate
    ent = create_entity(EntityCreate(name="Foreign " + tax_id, type="supplier", tax_id=tax_id), ae)
    assert ent.tax_id == tax_id
    assert update_entity(ent.id, EntityUpdate(tax_id=tax_id), ae).tax_id == tax_id


@pytest.mark.parametrize("trn", ["AE100123456700003", "ae 100 123 456 700 003", "TRN 100123456700003",
                                 "100-1234-5670-0003"])
def test_ae_party_trn_with_prefix_or_dashes_is_cleaned(ae, trn):
    from app.api.entities import create_entity
    from app.schemas.entity import EntityCreate
    assert create_entity(EntityCreate(name="Party " + trn, type="client", tax_id=trn), ae).tax_id \
        == "100123456700003"


@pytest.mark.parametrize("trn", ["AE10012345670000", "AE1001234567000A"])
def test_ae_party_prefixed_bad_trn_is_refused(ae, trn):
    from app.api.entities import create_entity
    from app.schemas.entity import EntityCreate
    with pytest.raises(HTTPException) as e:
        create_entity(EntityCreate(name="Party " + trn, type="client", tax_id=trn), ae)
    assert e.value.status_code == 422
    assert localize_detail(e.value.detail, "ar") != e.value.detail


def test_ae_locale_company_is_ae_whatever_its_base_currency():
    from types import SimpleNamespace
    from app.services.documents.branding import company_country
    assert company_country(SimpleNamespace(locale="ae", base_currency="USD")) == "AE"


def test_non_ae_party_tax_id_unchecked():
    db = _make_session(SEED_ACCOUNTS, _parent_code_ir, "uk")
    try:
        from app.api.entities import create_entity
        from app.schemas.entity import EntityCreate
        assert create_entity(EntityCreate(name="X", type="client", tax_id="12345"), db).tax_id == "12345"
    finally:
        db.close()
