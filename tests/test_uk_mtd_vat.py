"""UK Making Tax Digital, part one (roadmap 2026-09 §3.6): tax years, ITSA
quarters, VAT periods and deadlines, MTD settings, and VAT return boxes 1–9
with the MTD VAT API body."""
from __future__ import annotations

import csv
import io
import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core.auth import CSRF_COOKIE, create_session_token, generate_csrf_token
from app.core.config import settings
from app.db.tenant import use_company
from app.models.company import Company
from app.models.credit_note import CreditNote
from app.models.invoice import Invoice
from app.models.invoice_item import InvoiceItem
from app.services.uk_mtd import periods as P
from app.services.uk_mtd import settings as S
from app.services.uk_mtd.vat import vat_return


# --- tax years and ITSA quarters --------------------------------------------------------

@pytest.mark.parametrize("d, year", [(date(2026, 4, 5), 2025), (date(2026, 4, 6), 2026), (date(2027, 1, 1), 2026)])
def test_tax_year_of(d, year):
    assert P.tax_year_of(d) == year


def test_tax_year_labels():
    assert P.tax_year_label(2026) == "2026-27"
    assert P.parse_tax_year("2026-27") == P.parse_tax_year(2026) == 2026
    for bad in ("2026-28", "abc", "1999-00"):
        with pytest.raises(ValueError):
            P.parse_tax_year(bad)
    assert P.tax_year_bounds(2026) == (date(2026, 4, 6), date(2027, 4, 5))


def test_itsa_quarters_standard_and_calendar():
    std = [(q.start, q.end, q.deadline) for q in P.itsa_quarters(2026)]
    assert std == [
        (date(2026, 4, 6), date(2026, 7, 5), date(2026, 8, 7)),
        (date(2026, 7, 6), date(2026, 10, 5), date(2026, 11, 7)),
        (date(2026, 10, 6), date(2027, 1, 5), date(2027, 2, 7)),
        (date(2027, 1, 6), date(2027, 4, 5), date(2027, 5, 7)),
    ]
    cal = [(q.start, q.end, q.deadline) for q in P.itsa_quarters(2026, "calendar")]
    assert cal[0] == (date(2026, 4, 1), date(2026, 6, 30), date(2026, 8, 7))
    assert cal[3] == (date(2027, 1, 1), date(2027, 3, 31), date(2027, 5, 7))
    assert P.itsa_quarters(2026)[2].cumulative_start == date(2026, 4, 6)
    assert P.itsa_quarter_of(date(2026, 10, 5)).quarter == 2
    assert P.itsa_quarter_of(date(2026, 10, 5), "calendar").quarter == 3
    with pytest.raises(ValueError):
        P.itsa_quarters(2026, "weekly")


# --- VAT periods -------------------------------------------------------------------------------

@pytest.mark.parametrize("end, stagger, start, deadline", [
    (date(2026, 3, 31), 1, date(2026, 1, 1), date(2026, 5, 7)),
    (date(2026, 6, 30), 1, date(2026, 4, 1), date(2026, 8, 7)),
    (date(2026, 1, 31), 2, date(2025, 11, 1), date(2026, 3, 7)),
    (date(2026, 2, 28), 3, date(2025, 12, 1), date(2026, 4, 7)),   # the 7th of the second month
    (date(2026, 11, 30), "monthly", date(2026, 11, 1), date(2027, 1, 7)),
])
def test_vat_periods_and_deadlines(end, stagger, start, deadline):
    p = P.vat_period_ending(end, stagger)
    assert (p.start, p.end, p.deadline) == (start, end, deadline)


def test_vat_period_validation_and_listing():
    for end, stagger in ((date(2026, 3, 30), 1), (date(2026, 4, 30), 1), (date(2026, 3, 31), 7)):
        with pytest.raises(ValueError):
            P.vat_period_ending(end, stagger)
    listed = P.vat_periods_before(date(2026, 9, 26), 1, count=3)
    assert [p.end for p in listed] == [date(2026, 9, 30), date(2026, 6, 30), date(2026, 3, 31)]
    assert len(P.vat_periods_before(date(2026, 9, 26), "monthly", count=4)) == 4


# --- settings ---------------------------------------------------------------------------------

@pytest.mark.parametrize("vrn, ok", [("GB999999973", True), ("999 9999 73", True), ("999999972", False),
                                     ("12345", False), ("", False)])
def test_vrn_checksum(vrn, ok):
    assert S.valid_vrn(vrn) is ok


# --- a UK company with invoices ------------------------------------------------------------------

@pytest.fixture()
def uk(db, client):
    c = Company(id=uuid.uuid4(), name="MTD Ltd", slug=f"mtd-{uuid.uuid4().hex[:8]}", locale="uk",
                base_currency="GBP", status="active", token_version=0)
    db.add(c)
    db.commit()

    def login(role="owner"):
        tok = create_session_token(user_id=str(uuid.uuid4()), username=role, is_admin=(role == "owner"),
                                   company_id=str(c.id), role=role)
        csrf = generate_csrf_token()
        client.cookies.set(settings.auth_cookie_name, tok)
        client.cookies.set(CSRF_COOKIE, csrf)
        from tests.conftest import _CSRFTestClient
        return _CSRFTestClient(client, csrf)
    yield {"company": c, "login": login}
    from tests.test_admin_audit import _purge_company
    _purge_company(db, str(c.id))


def _inv(db, uk, kind, lines, *, day=date(2026, 5, 10), status="issued", currency="GBP"):
    with use_company(uk["company"].id):
        inv = Invoice(id=uuid.uuid4(), number=f"U-{uuid.uuid4().hex[:6]}", kind=kind, status=status,
                      issue_date=day, due_date=day, amount=0, currency=currency)
        items = []
        for total, rate, treatment in lines:
            items.append(InvoiceItem(product_name="x", quantity=1, unit_price=total, line_total=total, tax_rate=rate,
                                     taxable=treatment == "standard" and rate > 0, tax_treatment=treatment))
        inv.items = items
        inv.amount = sum(t for t, _r, _tr in lines) + sum(t * r // 100 for t, r, tr in lines if tr == "standard")
        db.add(inv)
        db.commit()
    return inv


def _ret(db, uk, end=date(2026, 6, 30)):
    with use_company(uk["company"].id):
        return vat_return(db, P.vat_period_ending(end, 1), currency="GBP")


def test_the_nine_boxes(db, uk):
    sale = _inv(db, uk, "sales", [(1000, 20, "standard"), (500, 0, "zero_rated"), (300, 0, "exempt")])
    _inv(db, uk, "purchase", [(400, 20, "standard")])
    _inv(db, uk, "purchase", [(1000, 20, "reverse_charge")])        # e.g. services from abroad
    _inv(db, uk, "sales", [(9999, 20, "standard")], status="draft")  # not recognised
    _inv(db, uk, "sales", [(7777, 20, "standard")], day=date(2026, 7, 1))  # next period
    _inv(db, uk, "sales", [(50, 20, "standard")], currency="EUR")    # other currency: listed only
    with use_company(uk["company"].id):
        db.add(CreditNote(invoice_id=sale.id, kind="sales", date=date(2026, 6, 1), amount=180, currency="GBP",
                          note_type="reduction"))
        db.commit()
    r = _ret(db, uk)
    # the credit is 180 of a 2,000 gross invoice carrying 200 VAT → 18 VAT back
    b = r["boxes"]
    assert b["1"] == 200 + 200 - 18                  # sales VAT + reverse-charge VAT − credit
    assert b["2"] == 0 and b["3"] == b["1"]
    assert b["4"] == 80 + 200
    assert b["5"] == abs(b["3"] - b["4"]) == 102
    assert b["6"] == 1000 + 500 + 300 - (180 - 18)
    assert b["7"] == 400 + 1000
    assert b["8"] == b["9"] == 0
    assert r["direction"] == "payable"
    assert r["counts"] == {"sales": 1, "purchases": 2, "credit_notes": 1}
    assert [o["currency"] for o in r["other_currency"]] == ["EUR"]
    body = r["hmrc_body"]
    assert body["vatDueSales"] == 382.0 and body["netVatDue"] == 102.0
    assert body["totalValueSalesExVAT"] == 1638 and isinstance(body["totalValuePurchasesExVAT"], int)
    assert set(body) == {"periodKey", "vatDueSales", "vatDueAcquisitions", "totalVatDue", "vatReclaimedCurrPeriod",
                         "netVatDue", "totalValueSalesExVAT", "totalValuePurchasesExVAT",
                         "totalValueGoodsSuppliedExVAT", "totalAcquisitionsExVAT", "finalised"}


def test_a_repayment_period(db, uk):
    _inv(db, uk, "purchase", [(5000, 20, "standard")])
    r = _ret(db, uk)
    assert r["boxes"]["5"] == 1000 and r["direction"] == "repayable"


def test_settings_roundtrip_and_validation(db, uk):
    owner = uk["login"]("owner")
    assert owner.get("/tax/uk/settings").json()["vat_registered"] is False
    r = owner.put("/tax/uk/settings", json={"vat_registered": True, "vrn": "GB 999 9999 73", "vat_stagger": "2",
                                            "income_source": "self_employment"})
    assert r.status_code == 200, r.text
    assert r.json()["vrn"] == "999999973" and r.json()["vat_stagger"] == "2"
    for bad in ({"vrn": "123"}, {"vat_stagger": "5"}, {"income_source": "company"}, {"period_basis": "weekly"}):
        assert owner.put("/tax/uk/settings", json=bad).status_code == 422, bad
    acc = uk["login"]("accountant")
    assert acc.get("/tax/uk/settings").status_code == 200
    assert acc.put("/tax/uk/settings", json={"vat_registered": False}).status_code == 403


def test_vat_routes_and_csv(db, uk):
    _inv(db, uk, "sales", [(1000, 20, "standard")])
    owner = uk["login"]("owner")
    per = owner.get("/tax/uk/vat/periods").json()
    assert per["stagger"] == "1" and per["periods"][0]["end"].endswith(("-31", "-30"))
    r = owner.get("/tax/uk/vat/return?period_end=2026-06-30").json()
    assert r["boxes"]["1"] == 200 and r["period"]["deadline"] == "2026-08-07"
    assert owner.get("/tax/uk/vat/return?period_end=2026-06-29").status_code == 422
    assert owner.get("/tax/uk/vat/return?period_end=2026-05-31").status_code == 422   # not a stagger-1 quarter end
    c = owner.get("/tax/uk/vat/return/export?period_end=2026-06-30")
    assert c.status_code == 200 and c.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(c.text)))
    boxes = {row[0]: row[2] for row in rows if row and row[0].isdigit()}
    assert boxes["1"] == "200.00" and boxes["6"] == "1000" and len(boxes) == 9
    emp = uk["login"]("employee")
    assert emp.get("/tax/uk/vat/return?period_end=2026-06-30").status_code == 403


# --- reminder ----------------------------------------------------------------------------------------

def _refresh(db, uk, today):
    from app.models.notification import Notification
    from app.services.notification_service import refresh_notifications
    with use_company(uk["company"].id):
        refresh_notifications(db, today=today)
        db.commit()
        return {n.dedupe_key: n for n in db.execute(select(Notification).where(
            Notification.kind == "tax_filing", Notification.dismissed_at.is_(None))).scalars()}


def test_vat_return_reminder(db, uk):
    deadline = P.vat_period_ending(date(2026, 6, 30), 1).deadline      # 7 Aug 2026
    assert _refresh(db, uk, deadline - timedelta(days=5)) == {}       # not VAT registered yet
    with use_company(uk["company"].id):
        S.save_settings(db, vat_registered=True)
        db.commit()
    notes = _refresh(db, uk, deadline - timedelta(days=5))
    assert set(notes) == {"uk-vat-2026-06-30"} and notes["uk-vat-2026-06-30"].level == "warning"
    assert _refresh(db, uk, deadline - timedelta(days=1))["uk-vat-2026-06-30"].level == "high"
    assert _refresh(db, uk, deadline + timedelta(days=1)) == {}
    uk["company"].locale = "ir"
    db.commit()
    assert _refresh(db, uk, deadline - timedelta(days=3)) == {}


# --- the tax summary agrees with the return (bug #26) ------------------------------------------

def _summary(db, uk, start=date(2026, 4, 1), end=date(2026, 6, 30)):
    from app.services.tax_service import compute_tax_summary
    with use_company(uk["company"].id):
        return compute_tax_summary(db, start, end, currency="GBP")


def _credit(db, uk, inv, amount, *, day=date(2026, 6, 1)):
    with use_company(uk["company"].id):
        db.add(CreditNote(invoice_id=inv.id, kind=inv.kind, date=day, amount=amount, currency="GBP",
                          note_type="reduction"))
        db.commit()


def test_tax_summary_nets_credit_notes_like_box_1(db, uk):
    """Bug #26: /reports/tax-summary counted a credited sale's full VAT while
    box 1 deducted the VAT inside the credit note."""
    sale = _inv(db, uk, "sales", [(100, 20, "standard")], day=date(2026, 5, 10))
    _credit(db, uk, sale, 60)                     # £60 gross of £120 → £10 VAT back
    b, s = _ret(db, uk)["boxes"], _summary(db, uk)
    assert b["1"] == 10
    assert s["output_tax"] == b["1"] == 10
    assert s["net_tax"] == 10
    assert s["by_rate"]["20"]["output"] == 10
    assert s["by_treatment"]["standard"]["output"] == 10
    assert s["by_treatment"]["standard"]["base"] == 100 - (60 - 10) == b["6"]


def test_tax_summary_credit_notes_mixed_rates_and_purchases(db, uk):
    from decimal import Decimal as D
    sale = _inv(db, uk, "sales", [(1000, 20, "standard"), (500, 5, "standard"), (300, 0, "exempt")])  # £2,025 gross
    bill = _inv(db, uk, "purchase", [(400, 20, "standard")])
    _credit(db, uk, sale, 100)                    # 100 × 225 / 2,025 → £11.11 VAT back, £88.89 ex VAT
    _credit(db, uk, bill, 48)                     # £48 of a £480 bill → £8 input VAT back
    _credit(db, uk, sale, 50, day=date(2026, 7, 2))   # next period: not netted here
    b, s = _ret(db, uk)["boxes"], _summary(db, uk)
    assert s["output_tax"] == b["1"] == D("213.89")
    assert s["input_tax"] == b["4"] == 72
    assert s["net_tax"] == b["1"] - b["4"]
    # the credit's VAT spread over the invoice's rates, its base over its treatments, to the penny
    assert s["by_rate"]["20"] == {"output": D("190.12"), "input": 72, "base": D("950.62") + 360}
    assert s["by_rate"]["5"]["base"] == D("475.31")
    assert s["by_rate"]["5"]["output"] == D("23.77")
    assert s["by_treatment"]["standard"]["output"] == D("213.89")
    assert s["by_treatment"]["standard"]["input"] == 72
    assert s["by_treatment"]["standard"]["base"] == D("1425.93") + 360
    assert s["by_treatment"]["exempt"]["base"] == D("285.18")
    assert int(s["by_treatment"]["standard"]["base"] + s["by_treatment"]["exempt"]["base"] - 360) == b["6"]


def test_tax_summary_by_rate_base(db, uk):
    """Bug #38: by_rate[*].base was always 0 — the net of the lines at each
    rate was only ever added to by_treatment."""
    _inv(db, uk, "sales", [(100, 20, "standard")])
    s = _summary(db, uk)
    assert s["by_rate"]["20"] == {"output": 20, "input": 0, "base": 100}
    assert s["by_treatment"]["standard"]["base"] == 100


def test_tax_summary_by_rate_base_net_of_credit_notes(db, uk):
    sale = _inv(db, uk, "sales", [(100, 20, "standard")])
    _credit(db, uk, sale, 60)                     # £60 gross of £120 → £10 VAT, £50 ex VAT back
    b, s = _ret(db, uk)["boxes"], _summary(db, uk)
    assert s["by_rate"]["20"] == {"output": 10, "input": 0, "base": 50}
    assert s["by_rate"]["20"]["base"] == s["by_treatment"]["standard"]["base"] == b["6"]


def test_tax_summary_without_currency_keeps_to_the_base_currency(db, uk):
    """Bug #54: with no currency asked for, /reports/tax-summary added the VAT
    of a rial (OMR) invoice — and took back its credit note's — to the pound
    figures, unconverted; box 1 counts only base-currency invoices."""
    from app.services.tax_service import compute_tax_summary
    _inv(db, uk, "sales", [(100, 20, "standard")])
    omr = _inv(db, uk, "sales", [(1000, 20, "standard")], currency="OMR")
    with use_company(uk["company"].id):
        db.add(CreditNote(invoice_id=omr.id, kind="sales", date=date(2026, 6, 1), amount=600, currency="OMR",
                          note_type="reduction"))
        db.commit()
        s = compute_tax_summary(db, date(2026, 4, 1), date(2026, 6, 30))
    b = _ret(db, uk)["boxes"]
    assert s["currency"] == "GBP"
    assert s["output_tax"] == b["1"] == 20
    assert s["sales_invoice_count"] == 1
    assert s["by_rate"]["20"] == {"output": 20, "input": 0, "base": 100}
    # the rial invoice is listed as left out, as the return lists it
    assert [(o["number"], o["currency"], o["tax"]) for o in s["other_currency"]] == [(omr.number, "OMR", 200)]
    assert [o["number"] for o in s["other_currency"]] == [o["number"] for o in _ret(db, uk)["other_currency"]]
    # the endpoint, asked without a currency, gives the same
    r = uk["login"]().get("/reports/tax-summary?from=2026-04-01&to=2026-06-30")
    assert r.status_code == 200, r.text
    assert r.json()["output_tax"] == 20 and r.json()["currency"] == "GBP"
    # asked for rials, it gives the rial figures: 200 VAT less 100 inside the 600 note
    with use_company(uk["company"].id):
        assert compute_tax_summary(db, date(2026, 4, 1), date(2026, 6, 30), currency="OMR")["output_tax"] == 100


def test_a_voided_invoices_credit_notes_leave_the_return_and_the_summary(db, uk):
    """Bug #118: voiding an invoice reverses its credit notes' entries too, but
    box 1 / box 6 (and the tax summary) still deducted the notes."""
    live = _inv(db, uk, "sales", [(100, 20, "standard")])
    before_ret, before_sum = _ret(db, uk), _summary(db, uk)
    sale = _inv(db, uk, "sales", [(100, 20, "standard")])
    _credit(db, uk, sale, 24)                     # £24 gross of £120 → £4 VAT back
    with use_company(uk["company"].id):
        db.get(Invoice, sale.id).status = "voided"
        db.commit()
    r, s = _ret(db, uk), _summary(db, uk)
    assert r["boxes"] == before_ret["boxes"] and r["boxes"]["1"] == 20 and r["boxes"]["6"] == 100
    assert r["counts"]["credit_notes"] == 0
    assert s["output_tax"] == before_sum["output_tax"] == 20
    assert s["by_treatment"] == before_sum["by_treatment"] and s["by_rate"] == before_sum["by_rate"]
    _credit(db, uk, live, 24)                     # a live invoice's note still counts
    assert _ret(db, uk)["boxes"]["1"] == 16 and _summary(db, uk)["output_tax"] == 16
