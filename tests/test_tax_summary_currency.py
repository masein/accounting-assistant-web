"""Bug #54: with no currency asked for, the tax summary (/reports/tax-summary
and the AI assistant's get_tax_summary) keeps to the company's base currency —
for every country, not only the UK — and lists the invoices it left out."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date

import pytest

from app.db.tenant import use_company
from app.models.company import Company
from app.models.invoice import Invoice
from app.models.invoice_item import InvoiceItem
from app.services.tax_service import compute_tax_summary


@pytest.fixture(params=[("OMR", "AED"), ("AED", "OMR")], ids=["OM", "AE"])
def gulf(db, request):
    base, other = request.param
    c = Company(id=uuid.uuid4(), name=f"{base} LLC", slug=f"tsc-{uuid.uuid4().hex[:8]}", locale="default",
                base_currency=base, status="active", token_version=0)
    db.add(c)
    db.commit()
    yield {"company": c, "base": base, "other": other}
    from tests.test_admin_audit import _purge_company
    _purge_company(db, str(c.id))


def _inv(db, company, kind, total, rate, currency, number):
    with use_company(company.id):
        inv = Invoice(id=uuid.uuid4(), number=number, kind=kind, status="issued",
                      issue_date=date(2026, 5, 10), due_date=date(2026, 5, 10),
                      amount=total + total * rate // 100, currency=currency)
        inv.items = [InvoiceItem(product_name="x", quantity=1, unit_price=total, line_total=total,
                                 tax_rate=rate, taxable=True, tax_treatment="standard")]
        db.add(inv)
        db.commit()
    return inv


def test_gulf_tax_summary_defaults_to_the_base_currency(db, gulf):
    c, base, other = gulf["company"], gulf["base"], gulf["other"]
    _inv(db, c, "sales", 1000, 5, base, "S-BASE")
    _inv(db, c, "purchase", 400, 5, base, "P-BASE")
    _inv(db, c, "sales", 3000, 5, other, "S-OTHER")
    _inv(db, c, "purchase", 600, 5, "USD", "P-USD")
    with use_company(c.id):
        s = compute_tax_summary(db, date(2026, 4, 1), date(2026, 6, 30))
    assert s["currency"] == base
    assert (s["output_tax"], s["input_tax"], s["net_tax"]) == (50, 20, 30)
    assert (s["sales_invoice_count"], s["purchase_invoice_count"]) == (1, 1)
    left_out = sorted((o["number"], o["kind"], o["currency"], o["tax"]) for o in s["other_currency"])
    assert left_out == [("P-USD", "purchase", "USD", 30), ("S-OTHER", "sales", other, 150)]
    # asked for the other currency, it totals that one and lists the base-currency invoices
    with use_company(c.id):
        o = compute_tax_summary(db, date(2026, 4, 1), date(2026, 6, 30), currency=other.lower())
    assert o["currency"] == other and o["output_tax"] == 150 and o["input_tax"] == 0
    assert sorted(x["number"] for x in o["other_currency"]) == ["P-BASE", "P-USD", "S-BASE"]


def test_ai_tool_says_the_default_is_the_base_currency_and_lists_the_rest(db, gulf):
    import app.services.ai_accountant.read_tools as read_tools
    from app.services.ai_accountant.base import ToolContext
    c, base, other = gulf["company"], gulf["base"], gulf["other"]
    _inv(db, c, "sales", 1000, 5, base, "S-BASE")
    _inv(db, c, "sales", 3000, 5, other, "S-OTHER")
    with use_company(c.id):
        data = asyncio.run(read_tools.GetTaxSummary().run(
            ToolContext(db=db, user_id="u", username="t"),
            read_tools.GetTaxSummaryInput(from_date=date(2026, 4, 1), to_date=date(2026, 6, 30))))
    assert data["currency"] == base and data["output_tax"] == 50
    assert [x["number"] for x in data["other_currency"]] == ["S-OTHER"]
    field = read_tools.GetTaxSummaryInput.model_fields["currency"].description
    assert "base currency" in field and "defaults to all" not in field
    assert "other_currency" in read_tools.GetTaxSummary.description
