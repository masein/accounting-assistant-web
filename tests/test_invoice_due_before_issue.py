"""#69: an invoice whose due date is before its issue date is refused with a
422 (it was saved and was overdue from the moment it was made) — on create,
and on edit, where the date not sent is the one already on the invoice."""
from __future__ import annotations

import uuid

from sqlalchemy import select

from app.models.invoice import Invoice

MSG = "due_date is before the invoice's issue date."


def _payload(number, issue, due):
    return {"number": number, "kind": "sales", "status": "draft", "issue_date": issue, "due_date": due,
            "amount": 0, "currency": "IRR", "items": [{"product_name": "a", "quantity": 1, "unit_price": 1000}]}


def test_create_with_due_before_issue_is_422_and_not_saved(auth_client, db):
    number = f"DB-{uuid.uuid4().hex[:6]}"
    r = auth_client.post("/invoices", json=_payload(number, "2026-12-04", "2026-11-01"))
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == MSG
    db.expire_all()
    assert db.execute(select(Invoice).where(Invoice.number == number)).scalar_one_or_none() is None


def test_message_in_the_readers_language(auth_client):
    r = auth_client.post("/invoices", json=_payload(f"DB-{uuid.uuid4().hex[:6]}", "2026-12-04", "2026-11-01"),
                         headers={"X-UI-Language": "fa"})
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == "سررسید پیش از تاریخ صدور فاکتور است."


def test_due_on_issue_day_is_fine(auth_client):
    r = auth_client.post("/invoices", json=_payload(f"DB-{uuid.uuid4().hex[:6]}", "2026-12-04", "2026-12-04"))
    assert r.status_code == 201, r.text
    assert auth_client.delete(f"/invoices/{r.json()['id']}").status_code in (200, 204)


def test_edit_cannot_put_due_before_issue(auth_client, db):
    r = auth_client.post("/invoices", json=_payload(f"DB-{uuid.uuid4().hex[:6]}", "2026-12-04", "2026-12-31"))
    assert r.status_code == 201, r.text
    inv_id = r.json()["id"]
    try:
        # only the due date sent: compared with the issue date on the invoice
        r = auth_client.patch(f"/invoices/{inv_id}", json={"due_date": "2026-11-01"})
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == MSG
        # only the issue date sent: compared with the due date on the invoice
        r = auth_client.patch(f"/invoices/{inv_id}", json={"issue_date": "2027-01-15"})
        assert r.status_code == 422, r.text
        # both sent, the wrong way round
        r = auth_client.patch(f"/invoices/{inv_id}", json={"issue_date": "2026-12-10", "due_date": "2026-12-09"})
        assert r.status_code == 422, r.text
        db.expire_all()
        row = db.get(Invoice, uuid.UUID(inv_id))
        assert (row.issue_date.isoformat(), row.due_date.isoformat()) == ("2026-12-04", "2026-12-31")
        # a good edit still goes through
        r = auth_client.patch(f"/invoices/{inv_id}", json={"issue_date": "2026-12-10", "due_date": "2027-01-09"})
        assert r.status_code == 200, r.text
        assert (r.json()["issue_date"], r.json()["due_date"]) == ("2026-12-10", "2027-01-09")
    finally:
        assert auth_client.delete(f"/invoices/{inv_id}").status_code in (200, 204)
