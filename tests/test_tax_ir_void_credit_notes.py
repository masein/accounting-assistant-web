"""Bug #138: voiding an Iranian invoice that carries reduction credit notes
must take the notes off the seasonal VAT return, the TTMS report and the tax
summary, as it takes the invoice off them (void reverses both entries)."""
from __future__ import annotations

from app.db.tenant import use_company
from app.services import tax_ir
from tests.test_tax_ir import SUMMER_1405, _api_credit, _api_invoice, _j, _vat_ledger, ir_api  # noqa: F401


def test_voided_invoice_credit_notes_leave_the_ir_return_and_the_tax_summary(db, ir_api):  # noqa: F811
    c, cid = ir_api
    ret_q = "/tax/ir/vat-return?year=1405&season=2"
    sum_q = f"/reports/tax-summary?from={_j(1405, 4, 1).isoformat()}&to={_j(1405, 6, 31).isoformat()}"
    ret0, sum0 = c.get(ret_q).json(), c.get(sum_q).json()

    inv = _api_invoice(c, 1_000_000, "V138")                     # VAT 100,000
    _api_credit(c, inv, 330_000)                                 # 30,000 VAT back
    assert c.get(ret_q).json()["sales"]["returns_vat"] == ret0["sales"]["returns_vat"] + 30_000
    assert c.post(f"/invoices/{inv['id']}/void", json={}).status_code == 200

    ret, summ = c.get(ret_q).json(), c.get(sum_q).json()
    assert ret["sales"]["returns_vat"] == ret0["sales"]["returns_vat"]
    assert ret["sales"]["returns_base"] == ret0["sales"]["returns_base"]
    assert ret["net"] == ret0["net"] and ret["output_vat"] == ret0["output_vat"]
    assert ret["reconciliation"]["matches"] is True
    assert summ["output_tax"] == sum0["output_tax"] and summ["net_tax"] == sum0["net_tax"]
    with use_company(cid):
        rep = tax_ir.quarterly_report(db, SUMMER_1405, include_moadian=True)
    assert rep["totals"]["sales"]["returns_vat"] == 0 and rep["totals"]["sales"]["returns_base"] == 0
    assert _vat_ledger(db, cid, "V138")[1] == 0                  # the books agree: nothing left in output VAT
