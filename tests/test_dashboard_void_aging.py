"""Bug #126: a voided invoice must leave the owner dashboard's AR aging.

Voiding posts reversals of the invoice's journal, its credit notes and its
payments; the reversals named no party, so the aging put them on "Unassigned
client" and the customer kept the invoice less its credit notes (990,000 of
1,100,000) and the overdue-receivables alert counted it."""
from __future__ import annotations

import pytest

from tests.test_tax_ir import ir_api  # noqa: F401


def _aging(c):
    d = c.get("/reports/owner-dashboard").json()
    return {r["name"]: r["total"] for r in d["ar_aging"]}, d


@pytest.mark.parametrize("paid", [0, 300_000])
def test_a_voided_invoice_leaves_the_dashboard_ar_aging(db, ir_api, paid):  # noqa: F811
    c, _ = ir_api
    ent = c.post("/entities", json={"name": "مشتری باطل", "type": "client", "allow_duplicate": True})
    assert ent.status_code in (200, 201), ent.text
    ent = ent.json()
    r = c.post("/invoices", json={"number": f"V126-{paid}", "kind": "sales", "status": "issued", "amount": 0,
                                  "issue_date": "2026-11-10", "due_date": "2026-11-10", "entity_id": ent["id"],
                                  "items": [{"product_name": "svc", "quantity": 1, "unit_price": 1_000_000,
                                             "tax_rate": 10}]})
    assert r.status_code == 201, r.text
    inv = r.json()
    r = c.post(f"/invoices/{inv['id']}/credit-notes", json={"amount": 110_000, "date": "2026-11-12", "reason": "t"})
    assert r.status_code == 201, r.text
    if paid:
        r = c.post(f"/invoices/{inv['id']}/payments", json={"amount": paid, "date": "2026-11-15"})
        assert r.status_code == 201, r.text
    before, _ = _aging(c)
    assert before.get(ent["name"]) == 990_000 - paid      # the open invoice is in the aging

    assert c.post(f"/invoices/{inv['id']}/void", json={"reason": "x"}).status_code == 200
    after, d = _aging(c)
    assert ent["name"] not in after
    assert "Unassigned client" not in after               # the reversals don't land on nobody
    assert not any(a["title"] == "Overdue receivables" for a in d["alerts"])


def test_a_reversal_names_the_parties_of_the_entry_it_reverses(db, ir_api):  # noqa: F811
    from uuid import UUID

    from sqlalchemy import select

    from app.db.tenant import use_company
    from app.models.entity import TransactionEntity
    from app.models.invoice import Invoice
    from app.services.reporting.ledger_service import LedgerService
    c, cid = ir_api
    ent = c.post("/entities", json={"name": "مشتری برگشت", "type": "client", "allow_duplicate": True}).json()
    inv = c.post("/invoices", json={"number": "R126", "kind": "sales", "status": "issued", "amount": 0,
                                    "issue_date": "2026-11-10", "due_date": "2026-11-10", "entity_id": ent["id"],
                                    "items": [{"product_name": "svc", "quantity": 1, "unit_price": 500,
                                               "tax_rate": 0}]}).json()
    with use_company(cid):
        tid = db.execute(select(Invoice.transaction_id).where(Invoice.id == UUID(inv["id"]))).scalar_one()
        src = {(link.entity_id, link.role) for link in db.execute(
            select(TransactionEntity).where(TransactionEntity.transaction_id == tid)).scalars()}
        assert src
        rev = LedgerService(db).reverse_journal_entry(transaction_id=tid)
        got = {(link.entity_id, link.role) for link in db.execute(
            select(TransactionEntity).where(TransactionEntity.transaction_id == rev.transaction_id)).scalars()}
    assert got == src
