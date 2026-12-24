"""#168: a blank (whitespace-only) line name is refused with a 422 naming the
line before anything is saved, and a line already saved with an empty name
(from before the fix) no longer breaks the invoice list or voiding."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.invoice import Invoice
from app.models.invoice_item import InvoiceItem


@pytest.fixture()
def client_entity(auth_client, db):
    ent = auth_client.post("/entities", json={"type": "client", "name": f"Blank line {uuid.uuid4().hex[:6]}"}).json()
    yield ent
    # The suite shares one SQLite database and another module wipes
    # transactions wholesale, so remove what this test created (as in
    # test_invoice_lifecycle_http.py).
    from app.models.credit_note import CreditNote
    from app.models.payment import Payment
    db.rollback()
    ent_id = uuid.UUID(ent["id"])
    inv_ids = [i for (i,) in db.execute(select(Invoice.id).where(Invoice.entity_id == ent_id)).all()]
    for row in db.execute(select(Payment).where(Payment.invoice_id.in_(inv_ids))).scalars().all():
        db.delete(row)
    for row in db.execute(select(CreditNote).where(
            (CreditNote.invoice_id.in_(inv_ids)) | (CreditNote.entity_id == ent_id))).scalars().all():
        db.delete(row)
    for row in db.execute(select(Invoice).where(Invoice.id.in_(inv_ids))).scalars().all():
        db.delete(row)
    db.commit()


def _payload(number, name):
    return {
        "number": number, "kind": "sales", "status": "draft",
        "issue_date": "2026-06-01", "due_date": "2026-06-30", "amount": 0, "currency": "IRR",
        "items": [{"product_name": "ok", "quantity": 1, "unit_price": 1000},
                  {"product_name": name, "quantity": 1, "unit_price": 1000}],
    }


@pytest.mark.parametrize("name", ["  ", "", "\t\n"])
def test_blank_line_name_is_422_naming_the_line_and_not_saved(auth_client, db, name):
    number = f"BL-{uuid.uuid4().hex[:6]}"
    r = auth_client.post("/invoices", json=_payload(number, name))
    assert r.status_code == 422, r.text
    locs = [e["loc"] for e in r.json()["errors"]]
    assert ["body", "items", 1, "product_name"] in locs, locs
    db.expire_all()
    assert db.execute(select(Invoice).where(Invoice.number == number)).scalar_one_or_none() is None


def test_line_name_is_stripped_on_create(auth_client):
    r = auth_client.post("/invoices", json=_payload(f"BL-{uuid.uuid4().hex[:6]}", "  Widget  "))
    assert r.status_code == 201, r.text
    assert [i["product_name"] for i in r.json()["items"]] == ["ok", "Widget"]
    assert auth_client.delete(f"/invoices/{r.json()['id']}").status_code in (200, 204)


def test_already_saved_empty_line_name_does_not_break_list_or_void(auth_client, db, client_entity):
    r = auth_client.post("/invoices", json={**_payload(f"BL-{uuid.uuid4().hex[:6]}", "fine"), "status": "issued",
                                            "entity_id": client_entity["id"]})
    assert r.status_code == 201, r.text
    inv_id = r.json()["id"]
    # a row saved before #168 was fixed: the name stripped to ''
    item = db.execute(select(InvoiceItem).where(InvoiceItem.invoice_id == uuid.UUID(inv_id),
                                                InvoiceItem.product_name == "fine")).scalar_one()
    item.product_name = ""
    db.commit()

    lst = auth_client.get("/invoices")
    assert lst.status_code == 200, lst.text
    assert inv_id in {i["id"] for i in lst.json()}
    v = auth_client.post(f"/invoices/{inv_id}/void")
    assert v.status_code == 200, v.text


# --- lines built in code from another record (review of #168) ---------------------------------------------------

from tests.test_time_billing_and_fees_http import _ent, co  # noqa: E402,F401 — fixture: a private company


def test_converting_a_quote_with_a_line_saved_blank_is_a_clean_422(co, db):
    from app.db.tenant import use_company
    from app.models.quote import Quote, QuoteItem
    api, cid = co
    cust = _ent(api, "client")
    q = api.post("/quotes", json={"issue_date": "2026-09-01", "valid_until": "2099-12-31", "currency": "IRR",
                                  "entity_id": cust["id"], "items": [
                                      {"product_name": "Design", "quantity": 1, "unit_price": 1000},
                                      {"product_name": "fine", "quantity": 1, "unit_price": 1000}]})
    assert q.status_code == 201, q.text
    with use_company(cid):
        item = db.execute(select(QuoteItem).where(QuoteItem.quote_id == uuid.UUID(q.json()["id"]),
                                                  QuoteItem.product_name == "fine")).scalar_one()
        item.product_name = ""                       # a quote line saved before #168
        db.commit()
    r = api.post(f"/quotes/{q.json()['id']}/convert", json={}, headers={"X-UI-Language": "fa"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "ردیف \u2068۲\u2069 نام ندارد؛ برایش نامی بنویسید و دوباره امتحان کنید."
    with use_company(cid):
        db.expire_all()
        assert db.get(Quote, uuid.UUID(q.json()["id"])).status != "converted"
        assert db.execute(select(Invoice).where(Invoice.entity_id == uuid.UUID(cust["id"]))).first() is None


def test_billing_an_order_line_with_a_blank_description_is_a_clean_422(co):
    api, _cid = co
    sup = _ent(api, "supplier")
    po = api.post("/purchase-orders", json={"entity_id": sup["id"], "order_date": "2026-09-01", "status": "issued",
                                            "lines": [{"description": "Steel", "ordered_qty": 1, "unit_price": 1000},
                                                      {"description": "  ", "ordered_qty": 1, "unit_price": 1000}]})
    assert po.status_code == 201, po.text
    po = po.json()
    rc = api.post(f"/purchase-orders/{po['id']}/receipts", json={"receipt_date": "2026-09-05", "lines": [
        {"po_line_id": ln["id"], "quantity": 1} for ln in po["lines"]]})
    assert rc.status_code == 201, rc.text
    r = api.post(f"/purchase-orders/{po['id']}/bill", json={})
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "Line 2 has no name; give it a name and try again."


def test_a_manual_time_line_with_a_blank_description_reads_as_manual_line(co):
    api, _cid = co
    c = _ent(api, "client")
    r = api.post("/time/invoice", json={"client_id": c["id"], "invoice_date": "2026-06-30",
                                        "manual_lines": [{"description": "   ", "amount": 5000}]})
    assert r.status_code == 201, r.text
    assert [ln["description"] for ln in r.json()["preview"]["manual_lines"]] == ["Manual line"]


def test_an_assistant_invoice_line_with_a_blank_description_is_refused_when_proposed():
    """Refused when the assistant proposes it, not left to fail (500) when the user approves."""
    from pydantic import ValidationError

    from app.services.ai_accountant.invoice_tools import ProposeCreateInvoiceInput
    with pytest.raises(ValidationError) as e:
        ProposeCreateInvoiceInput(kind="sales", party="x", lines=[{"description": "   ", "unit_price": 1}])
    assert ("lines", 0, "description") in [err["loc"] for err in e.value.errors()]
    ok = ProposeCreateInvoiceInput(kind="sales", party="x", lines=[{"description": "  Consulting ", "unit_price": 1}])
    assert ok.lines[0].description == "Consulting"
