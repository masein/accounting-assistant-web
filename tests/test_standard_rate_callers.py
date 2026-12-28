"""A standard-rated line with no code and no rate takes the country's standard
rate on every path that builds invoice lines, not only POST /invoices (#122):
a recurring template saved and run, and an invoice the assistant proposes."""
from __future__ import annotations

import json
import uuid
from datetime import date

from sqlalchemy import select

from app.db.tenant import use_company
from tests.test_ai_guardrails import _calls, _chat, _login, _text, co  # noqa: F401  (fixture)
from tests.test_recurring_invoices import customer, iran_rates  # noqa: F401  (fixtures)


def test_recurring_template_line_without_a_rate_bills_the_standard_rate(auth_client, db, customer, iran_rates):
    from app.models.invoice import Invoice
    from app.models.recurring_invoice import RecurringInvoice
    line = {"product_name": "Hosting", "quantity": 1, "unit_price": 5_000_000}
    r = auth_client.post("/recurring-invoices", json={
        "entity_id": customer["id"], "currency": "IRR", "start_date": date.today().isoformat(),
        "frequency": "monthly", "calendar": "gregorian", "terms_days": 10, "items": [line]})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["generated"]["issued"] == 1
    assert t["total"] == 5_500_000                                   # 10% IR standard rate
    # saved as "no rate", not 0, so every later run still takes the standard rate
    row = db.get(RecurringInvoice, uuid.UUID(t["id"]))
    assert json.loads(row.items)[0]["tax_rate"] is None
    [inv] = db.execute(select(Invoice).where(Invoice.recurring_invoice_id == row.id)).scalars().all()
    assert inv.amount == 5_500_000
    assert inv.items[0].tax_code == "IR_VAT_STANDARD" and float(inv.items[0].tax_rate) == 10.0
    # a rate of 0 sent is kept
    t0 = auth_client.post("/recurring-invoices", json={
        "entity_id": customer["id"], "currency": "IRR", "start_date": date.today().isoformat(),
        "frequency": "monthly", "calendar": "gregorian", "terms_days": 10,
        "items": [{**line, "tax_rate": 0}], "generate_now": False}).json()
    assert t0["total"] == 5_000_000


def _seed_rates(db, co):
    from app.services.tax_rate_service import seed_tax_rates
    with use_company(co["cid"]):
        seed_tax_rates(db)
        db.commit()


def test_assistant_invoice_line_without_a_rate_bills_the_standard_rate(client, db, co):
    from app.models.invoice import Invoice
    _seed_rates(db, co)
    api = _login(client, co["cid"], co["owner"])
    assert api.post("/entities", json={"type": "client", "name": "Aria Co"}).status_code in (200, 201)
    res = _chat(db, co, _calls(("propose_create_invoice", {
        "party": "Aria Co", "number": "INV-AI-122", "issue_date": "2026-11-10",
        "lines": [{"description": "Consulting", "quantity": 1, "unit_price": 1_000_000}]})), _text("Drafted."))
    card = res.proposals[0]
    assert card["preview"]["tax"] == 100_000 and card["preview"]["total"] == 1_100_000   # the card shows what posts
    r = api.post("/ai-accountant/execute", json={"confirmation_token": card["confirmation_token"]})
    assert r.status_code == 200, r.text
    with use_company(co["cid"]):
        inv = db.execute(select(Invoice).where(Invoice.number == "INV-AI-122")).scalar_one()
        assert inv.amount == 1_100_000
        # the same code as a line made in the form or sent to POST /invoices
        assert inv.items[0].tax_code == "IR_VAT_STANDARD" and float(inv.items[0].tax_rate) == 10.0


def test_assistant_invoice_line_with_a_zero_rate_keeps_it(client, db, co):
    from app.models.invoice import Invoice
    _seed_rates(db, co)
    api = _login(client, co["cid"], co["owner"])
    assert api.post("/entities", json={"type": "client", "name": "Aria Co"}).status_code in (200, 201)
    res = _chat(db, co, _calls(("propose_create_invoice", {
        "party": "Aria Co", "number": "INV-AI-0", "issue_date": "2026-11-10",
        "lines": [{"description": "Consulting", "quantity": 1, "unit_price": 1_000_000, "tax_rate": 0}]})),
        _text("Drafted."))
    card = res.proposals[0]
    assert card["preview"]["total"] == 1_000_000
    assert api.post("/ai-accountant/execute", json={"confirmation_token": card["confirmation_token"]}).status_code == 200
    with use_company(co["cid"]):
        assert db.execute(select(Invoice).where(Invoice.number == "INV-AI-0")).scalar_one().amount == 1_000_000
