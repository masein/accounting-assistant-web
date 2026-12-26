"""A line's quantity the 4-place column can't hold (#183).

Quantity 0.000001 was accepted, stored as 0.0000, and the invoice then failed
to read back: the create answered 500 with the invoice already committed, and
GET /invoices answered 500 for the whole company from then on. 0.0001 × 1000
rials was issued as a zero-value invoice."""
from __future__ import annotations

import uuid

import pytest

from tests.test_invoice_commitment_ai_tools import world  # noqa: F401 — fixture
from tests.test_statement_export import _company


@pytest.fixture()
def ir(client, db):
    from tests.test_admin_audit import _purge_company
    api, cid = _company(client, db, "ir", "IRR")
    yield api, cid
    client.cookies.clear()
    _purge_company(db, cid)


def _post(api, number, items):
    return api.post("/invoices", json={"number": number, "kind": "sales", "status": "issued",
                                       "issue_date": "2026-12-01", "due_date": "2026-12-01", "amount": 0,
                                       "items": items})


def _numbers(api):
    r = api.get("/invoices")
    assert r.status_code == 200, r.text
    return {x["number"] for x in r.json()}


@pytest.mark.parametrize("qty", [1e-6, 1e-7, 1e-9, 0.00009])
def test_a_quantity_below_the_columns_places_is_refused_and_nothing_is_kept(ir, qty):
    api, _ = ir
    r = _post(api, "TINY-1", [{"product_name": "x", "quantity": qty, "unit_price": 1000, "tax_rate": 10}])
    assert r.status_code == 422, r.text
    assert "TINY-1" not in _numbers(api)


def test_a_line_that_rounds_to_nothing_is_refused(ir):
    api, _ = ir
    # 0.0001 × 1000 rials is 0.1 rial: 0 once rounded to whole rials
    r = _post(api, "TINY-2", [{"product_name": "x", "quantity": 0.0001, "unit_price": 1000, "tax_rate": 10}])
    assert r.status_code == 422, r.text
    assert "rounds to 0" in r.json()["detail"]
    assert "TINY-2" not in _numbers(api)
    # a Persian page reads the refusal in Persian
    r = api.post("/invoices", headers={"X-UI-Language": "fa"}, json={
        "number": "TINY-2", "kind": "sales", "status": "issued", "issue_date": "2026-12-01",
        "due_date": "2026-12-01", "amount": 0,
        "items": [{"product_name": "x", "quantity": 0.0001, "unit_price": 1000, "tax_rate": 10}]})
    assert r.status_code == 422, r.text
    said = r.json()["detail"]
    assert "rounds to 0" not in said and any("\u0600" <= ch <= "\u06ff" for ch in said), said


def test_the_smallest_quantity_that_still_costs_something_is_kept(ir):
    api, _ = ir
    r = _post(api, "TINY-3", [{"product_name": "x", "quantity": 0.0001, "unit_price": 10000, "tax_rate": 10}])
    assert r.status_code == 201, r.text
    assert r.json()["items"][0]["quantity"] == 0.0001 and r.json()["items"][0]["line_total"] == 1
    # a free line (no price) still goes through: it isn't the quantity that makes it 0
    r = _post(api, "TINY-4", [{"product_name": "gift", "quantity": 1, "unit_price": 0}])
    assert r.status_code == 201, r.text


def test_a_line_already_stored_with_quantity_zero_does_not_break_the_list(ir, db):
    from app.db.tenant import use_company
    from app.models.invoice_item import InvoiceItem
    api, cid = ir
    r = _post(api, "TINY-5", [{"product_name": "x", "quantity": 1, "unit_price": 1000}])
    assert r.status_code == 201, r.text
    # what the bug left behind in companies it already hit
    with use_company(cid):
        n = db.query(InvoiceItem).filter(InvoiceItem.invoice_id == uuid.UUID(r.json()["id"])).update({"quantity": 0})
        db.commit()
    assert n == 1
    assert "TINY-5" in _numbers(api)
    assert api.get(f"/invoices/{r.json()['id']}/pdf").status_code == 200


def test_a_line_left_by_both_this_bug_and_168_still_lists_and_new_ones_are_refused(ir, db):
    from app.db.tenant import use_company
    from app.models.invoice_item import InvoiceItem
    api, cid = ir
    r = _post(api, "TINY-168", [{"product_name": "x", "quantity": 1, "unit_price": 1000}])
    assert r.status_code == 201, r.text
    # a row saved before either fix: quantity 0 (#183) and an empty name (#168)
    with use_company(cid):
        n = db.query(InvoiceItem).filter(InvoiceItem.invoice_id == uuid.UUID(r.json()["id"])).update(
            {"quantity": 0, "product_name": ""})
        db.commit()
    assert n == 1
    assert "TINY-168" in _numbers(api)
    # a new line with both faults is refused cleanly and nothing is kept
    r = _post(api, "TINY-168B", [{"product_name": "  ", "quantity": 1e-6, "unit_price": 1000}])
    assert r.status_code == 422, r.text
    assert "TINY-168B" not in _numbers(api)


def test_a_quantity_past_the_columns_places_is_rounded_before_it_is_billed(ir):
    api, _ = ir
    # 0.00015 was billed as 0.00015 × 10000 = 2 (1.5 half-up) but stored as 0.0002
    r = _post(api, "TINY-6", [{"product_name": "x", "quantity": 0.00015, "unit_price": 10000},
                              {"product_name": "y", "quantity": 0.33333, "unit_price": 30000}])
    assert r.status_code == 201, r.text
    items = sorted(r.json()["items"], key=lambda x: x["product_name"])
    assert [(x["quantity"], x["line_total"]) for x in items] == [(0.0002, 2), (0.3333, 9999)]


def test_an_old_recurring_template_with_a_tiny_quantity_still_lists_and_forecasts(ir, db):
    import json
    from app.db.tenant import use_company
    from app.models.recurring_invoice import RecurringInvoice
    api, cid = ir
    ent = api.post("/entities", json={"type": "client", "name": "Old Sub Co"}).json()
    r = api.post("/recurring-invoices", json={
        "entity_id": ent["id"], "currency": "IRR", "start_date": "2027-01-01", "frequency": "monthly",
        "generate_now": False, "items": [{"product_name": "Hosting", "quantity": 1, "unit_price": 5000}]})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    # saved before this fix, when 1e-6 and 0.00004 were still accepted
    with use_company(cid):
        row = db.get(RecurringInvoice, uuid.UUID(tid))
        row.items = json.dumps([{"product_name": "Hosting", "quantity": 1, "unit_price": 5000},
                                {"product_name": "Old", "quantity": 1e-6, "unit_price": 1000},
                                {"product_name": "Dear", "quantity": 0.00004, "unit_price": 10_000_000}])
        db.commit()
    r = api.get("/recurring-invoices")
    assert r.status_code == 200, r.text
    # totalled as it was saved: 5000 + 0 + 400, the dear line isn't left out
    assert [x["total"] for x in r.json() if x["id"] == tid] == [5400]
    assert api.get(f"/recurring-invoices/{tid}").status_code == 200
    assert api.get("/reports/cash-forecast", params={"currency": "IRR"}).status_code == 200


@pytest.mark.parametrize("qty", [1e14, 1e25, 1e30])
def test_a_quantity_past_the_columns_size_is_refused_not_a_500(ir, qty):
    api, _ = ir
    r = _post(api, "TINY-7", [{"product_name": "x", "quantity": qty, "unit_price": 1}])
    assert r.status_code == 422, r.text
    assert "TINY-7" not in _numbers(api)


@pytest.mark.parametrize("qty", [1e14, 1e25, float("inf"), float("nan")])
def test_a_quantity_out_of_range_is_a_validation_error_not_an_arithmetic_one(qty):
    # decimal.InvalidOperation isn't a ValueError: pydantic would let it through as a 500
    from pydantic import ValidationError
    from app.schemas.invoice import InvoiceItemCreate
    with pytest.raises(ValidationError):
        InvoiceItemCreate(product_name="x", quantity=qty)
    assert InvoiceItemCreate(product_name="x", quantity=99999999999999.98).quantity == 99999999999999.98


def test_a_line_that_rounds_to_nothing_is_refused_with_a_line_total_sent_too(ir):
    api, _ = ir
    r = _post(api, "TINY-8", [{"product_name": "x", "quantity": 0.0001, "unit_price": 1000, "line_total": 0}])
    assert r.status_code == 422, r.text
    assert "rounds to 0" in r.json()["detail"]
    assert "TINY-8" not in _numbers(api)


def test_a_refused_line_leaves_no_invoice_in_a_session_the_caller_keeps(db):
    # the AI assistant's confirm calls create_invoice with its own session and
    # commits afterwards; the invoice flushed before the line was refused must go
    from fastapi import HTTPException
    from sqlalchemy import select
    from app.api.invoices import create_invoice
    from app.models.invoice import Invoice
    from app.schemas.invoice import InvoiceCreate, InvoiceItemCreate
    number = f"TINY-KEPT-{uuid.uuid4().hex[:6]}"
    with pytest.raises(HTTPException) as e:
        create_invoice(InvoiceCreate(number=number, kind="sales", status="issued", issue_date="2026-12-01",
                                     due_date="2026-12-01", amount=0, currency="IRR",
                                     items=[InvoiceItemCreate(product_name="x", quantity=0.0001, unit_price=1000)]), db)
    assert e.value.status_code == 422
    db.commit()
    assert db.execute(select(Invoice).where(Invoice.number == number)).scalars().all() == []


def test_the_assistant_drafts_with_the_invoices_quantity_rules(world, db):
    from pydantic import ValidationError
    from app.services.ai_accountant.base import ToolError
    from app.services.ai_accountant.invoice_tools import ProposeCreateInvoice, ProposeCreateInvoiceInput
    from tests.test_invoice_commitment_ai_tools import _run
    from app.services.ai_accountant.execute_service import execute_proposal
    ctx, party = world["ctx"], world["client"]["name"]
    # refused at draft time, not a 500 on Confirm
    with pytest.raises(ValidationError):
        ProposeCreateInvoiceInput(kind="sales", party=party,
                                  lines=[{"description": "x", "quantity": 1e-6, "unit_price": 1000}])
    with pytest.raises(ToolError) as e:
        _run(ProposeCreateInvoice(), ctx, ProposeCreateInvoiceInput(
            kind="sales", party=party, currency="IRR",
            lines=[{"description": "x", "quantity": 0.0001, "unit_price": 1000}]))
    assert "rounds to 0" in str(e.value)
    # the card shows what Confirm books: 0.3333 × 30000 = 9999, not 10000
    card = _run(ProposeCreateInvoice(), ctx, ProposeCreateInvoiceInput(
        kind="sales", party=party, currency="IRR", issue_date="2026-06-01",
        lines=[{"description": "y", "quantity": 0.33333, "unit_price": 30000}]))
    assert card["preview"]["subtotal"] == 9999
    execute_proposal(db, confirmation_token=card["confirmation_token"], actor_user_id="u1", actor_username="tester")
    db.commit()
    from sqlalchemy import select
    from app.models.invoice import Invoice
    inv = db.execute(select(Invoice).where(Invoice.number == card["preview"]["number"])).scalars().one()
    assert inv.amount == 9999
