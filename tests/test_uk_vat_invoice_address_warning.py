"""A VAT-registered UK company with no business address saved issues VAT invoices
without the supplier address the law asks for (#128, owner's option B). One check,
served with GET /tax/uk/settings, tells the invoices page so, whichever route issued the
invoice (the invoices page, a converted quote, billed time, the assistant)."""
from __future__ import annotations

from tests.test_module_crosscheck import _ok, uk  # noqa: F401  (fixture)


def _missing(api) -> bool:
    return _ok(api.get("/tax/uk/settings"))["missing_business_address"]


def _register(api):
    _ok(api.put("/tax/uk/settings", json={"vat_registered": True, "vrn": "GB333289454"}))


def test_registered_uk_company_without_address_is_told(uk):
    api = uk["api"]
    assert _missing(api) is False                      # not VAT-registered: no VAT invoices
    _register(api)
    assert _missing(api) is True


def test_a_converted_quote_issues_the_invoice_and_the_check_reports_it(uk):
    api = uk["api"]
    _register(api)
    who = _ok(api.post("/entities", json={"type": "client", "name": "Quote party"}), 201)
    q = _ok(api.post("/quotes", json={
        "issue_date": "2026-11-12", "valid_until": "2099-12-31", "currency": "GBP", "entity_id": who["id"],
        "items": [{"product_name": "x", "quantity": 1, "unit_price": 100, "tax_rate": 20}]}), 201)
    _ok(api.patch(f"/quotes/{q['id']}", json={"status": "accepted"}))
    inv = _ok(api.post(f"/quotes/{q['id']}/convert", json={"issue_date": "2026-11-12"}), 201)["invoice"]
    assert inv["status"] == "issued"
    assert _missing(api) is True


def test_any_address_field_the_invoice_prints_counts(uk):
    api = uk["api"]
    _register(api)
    # city and postcode only: the invoice prints them, so it is not without an address
    _ok(api.put("/admin/company-profile", json={"city": "London", "postal_code": "EC1A 1AA"}))
    assert _missing(api) is False
    _ok(api.put("/admin/company-profile", json={"city": "", "postal_code": "", "address": "1 Thames Street"}))
    assert _missing(api) is False


def test_not_a_uk_company_is_not_told(auth_client):
    _ok(auth_client.put("/tax/uk/settings", json={"vat_registered": True, "vrn": "GB333289454"}))
    assert _missing(auth_client) is False
