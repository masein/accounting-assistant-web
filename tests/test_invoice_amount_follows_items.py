"""An itemised invoice's amount is its lines' grand total (#92).

PATCH /invoices/<id> {"amount": 500} on a draft with one £100 + 20% VAT line
set amount (and so the receivable, balance_due and the PDF) to £500 while the
lines, the VAT and the VAT return still said £120. A direct amount that
disagrees with the lines is refused; the edit dialog re-sending the same total
still saves; an invoice without lines keeps its free amount."""
from __future__ import annotations

import pytest

from tests.test_statement_export import _company

LINE = [{"product_name": "Consulting", "quantity": 1, "unit_price": 100, "tax_rate": 20}]


@pytest.fixture()
def uk(client, db):
    from tests.test_admin_audit import _purge_company
    api, cid = _company(client, db, "uk", "GBP")
    yield api
    client.cookies.clear()
    _purge_company(db, cid)


def _draft(api, number, items):
    r = api.post("/invoices", json={"number": number, "kind": "sales", "status": "draft", "issue_date": "2026-05-10",
                                    "due_date": "2026-05-10", "amount": 0 if items else 80, "items": items})
    assert r.status_code == 201, r.text
    return r.json()


def _get(api, inv_id):
    return next(x for x in api.get("/invoices").json() if x["id"] == inv_id)


def test_a_direct_amount_cant_override_the_lines(uk):
    api = uk
    inv = _draft(api, "INV-A92-1", LINE)
    assert inv["amount"] == inv["grand_total"] == 120
    r = api.patch(f"/invoices/{inv['id']}", json={"amount": 500})
    assert r.status_code == 422, r.text
    r = api.patch(f"/invoices/{inv['id']}", json={"status": "issued"})
    assert r.status_code == 200, r.text
    got = _get(api, inv["id"])
    assert (got["amount"], got["grand_total"], got["balance_due"]) == (120, 120, 120)
    ledger = {x["account_code"]: x for x in api.get("/reports/ledger-summary").json()["rows"]}
    assert ledger["1100"]["debit_turnover"] == 120


def test_the_edit_dialog_resending_the_total_still_saves(uk):
    api = uk
    inv = _draft(api, "INV-A92-2", LINE)
    r = api.patch(f"/invoices/{inv['id']}", json={"amount": "120.00", "description": "Q2 work"})
    assert r.status_code == 200, r.text
    assert (r.json()["amount"], r.json()["grand_total"], r.json()["description"]) == (120, 120, "Q2 work")


def test_new_lines_set_the_amount_whatever_amount_is_sent(uk):
    api = uk
    inv = _draft(api, "INV-A92-3", LINE)
    r = api.patch(f"/invoices/{inv['id']}", json={"amount": 500, "items": LINE * 2})
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == r.json()["grand_total"] == 240


def test_an_invoice_without_lines_keeps_its_free_amount(uk):
    api = uk
    inv = _draft(api, "INV-A92-4", [])
    r = api.patch(f"/invoices/{inv['id']}", json={"amount": 500})
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == r.json()["grand_total"] == 500
