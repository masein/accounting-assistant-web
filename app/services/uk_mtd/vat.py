"""VAT return boxes 1–9 for an MTD VAT period, from the period's invoices.

* Box 1 output VAT on sales (reverse-charge purchases add their notional VAT
  here too), less the VAT inside the period's sales credit notes.
* Box 4 input VAT on purchases (and the reverse-charge notional VAT).
* Box 6 / 7 every sale / purchase ex VAT — standard, zero-rated, exempt and
  reverse-charge alike — net of credit notes, in whole pounds.
* Boxes 2, 8 and 9 (Northern Ireland goods movements with the EU) are 0: the
  books do not record them.

Each line's VAT is computed exactly as the invoice posted. Only invoices in
the company's base currency count; others are listed. The HMRC body uses the
MTD VAT API field names; ``periodKey`` comes from HMRC's obligations and is
left for the submitting software to fill.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.credit_note import CreditNote
from app.models.invoice import Invoice
from app.services.credit_note_vat import on_live_invoice, posted_vats
from app.services.tax_ir import _share
from app.services.tax_service import _line_tax, _notional_tax, half_even_vat
from app.services.uk_mtd.periods import VatPeriod
from app.core.money import exponent, plain

RECOGNISED = ("issued", "partially_paid", "paid", "credited")


def _split(inv: Invoice) -> dict[str, int]:
    """base (every line), vat (standard lines), reverse (notional VAT)."""
    items = list(inv.items or [])
    if not items:
        return {"base": plain(inv.amount or 0), "vat": 0, "reverse": 0}
    base = vat = reverse = 0
    old = half_even_vat(inv)
    for it in items:
        total = plain(it.line_total or 0)
        base += total
        treatment = getattr(it, "tax_treatment", "standard") or "standard"
        if treatment == "reverse_charge":
            reverse += _notional_tax(total, it.tax_rate, inv.currency, old)
        elif treatment == "standard":
            vat += _line_tax(total, it.tax_rate, it.taxable, inv.currency, old)
    return {"base": base, "vat": vat, "reverse": reverse}


def vat_return(db: Session, period: VatPeriod, *, currency: str) -> dict[str, Any]:
    currency = (currency or "GBP").upper()
    invoices = db.execute(
        select(Invoice).where(Invoice.issue_date >= period.start, Invoice.issue_date <= period.end,
                              Invoice.status.in_(RECOGNISED), Invoice.kind.in_(("sales", "purchase")))
        .options(selectinload(Invoice.items))
    ).scalars().all()
    box1 = box4 = box6 = box7 = 0
    counts = {"sales": 0, "purchases": 0, "credit_notes": 0}
    other_currency: list[dict] = []
    for inv in invoices:
        if (inv.currency or currency).upper() != currency:
            other_currency.append({"number": inv.number, "currency": inv.currency, "amount": plain(inv.amount or 0)})
            continue
        s = _split(inv)
        if inv.kind == "sales":
            counts["sales"] += 1
            box1 += s["vat"]
            box6 += s["base"]
        else:
            counts["purchases"] += 1
            box4 += s["vat"] + s["reverse"]
            box1 += s["reverse"]          # the customer accounts for the supplier's VAT
            box7 += s["base"]
    notes = db.execute(select(CreditNote).where(CreditNote.date >= period.start, CreditNote.date <= period.end,
                                                CreditNote.note_type == "reduction", on_live_invoice())).scalars().all()
    posted = posted_vats(db, notes)      # the VAT each note's entry reversed (issue #39)
    for cn in notes:
        if (cn.currency or currency).upper() != currency:
            continue
        inv = db.get(Invoice, cn.invoice_id) if cn.invoice_id else None
        vat = 0
        if inv is not None and cn.id in posted:
            vat = posted[cn.id]
        elif inv is not None:
            s = _split(inv)
            vat = _share(s["vat"], s["base"] + s["vat"], plain(cn.amount or 0), exponent(currency))
        side = inv.kind if inv is not None else ("purchase" if cn.kind == "purchase" else "sales")
        counts["credit_notes"] += 1
        if side == "sales":
            box1 -= vat
            box6 -= plain(cn.amount or 0) - vat
        else:
            box4 -= vat
            box7 -= plain(cn.amount or 0) - vat
    box2 = box8 = box9 = 0
    box3 = box1 + box2
    box5 = abs(box3 - box4)
    # HMRC: boxes 1-5 to the penny; boxes 6-9 in whole pounds, the pence left out
    # (docs/PLAN_PENCE.md, scenario Q8) — on the return shown as in the body filed
    box6, box7, box8, box9 = (int(b) for b in (box6, box7, box8, box9))
    body = {
        "periodKey": "",
        "vatDueSales": float(box1), "vatDueAcquisitions": float(box2), "totalVatDue": float(box3),
        "vatReclaimedCurrPeriod": float(box4), "netVatDue": float(box5),
        "totalValueSalesExVAT": box6, "totalValuePurchasesExVAT": box7,
        "totalValueGoodsSuppliedExVAT": box8, "totalAcquisitionsExVAT": box9,
        "finalised": False,
    }
    return {
        "period": period.as_dict(), "currency": currency,
        "boxes": {"1": box1, "2": box2, "3": box3, "4": box4, "5": box5, "6": box6, "7": box7, "8": box8, "9": box9},
        "direction": "payable" if box3 >= box4 else "repayable",
        "hmrc_body": body, "counts": counts, "other_currency": other_currency,
        "notes": [
            "Boxes 2, 8 and 9 (Northern Ireland goods movements with the EU) are not recorded and are 0.",
            "periodKey comes from HMRC's VAT obligations; your submitting software fills it in.",
            "Figures from your recorded invoices; check them before submitting.",
        ],
    }
