"""Deterministic VAT / sales-tax summary for a period.

Output tax = tax charged on sales invoices issued in the period; input tax =
tax incurred on purchase bills; net tax = output − input (what's payable to /
recoverable from the tax authority). Computed straight from invoice line
items so it matches what was posted. This is an ESTIMATE — the caveat below is
always attached and must always be surfaced to the user.
"""
from __future__ import annotations

from decimal import Decimal

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.credit_note import CreditNote
from app.models.invoice import Invoice
from app.core.money import exponent, issued_half_even, plain, quantize, tax_on, to_decimal

# Returned with every summary and surfaced to the user verbatim, even when the
# user asks to "just give me the number" (§17.6).
TAX_CAVEAT = (
    "This is an estimate based on the VAT/sales-tax rates recorded on your "
    "invoices — not a substitute for advice from a licensed tax professional. "
    "Filing thresholds, deadlines and rules vary by jurisdiction and change "
    "over time; verify current requirements with your tax authority or advisor."
)


def _line_tax(line_total, tax_rate, taxable: bool, currency: str | None = None, half_even: bool = False):
    """A line's VAT to its currency's places, half-up (the penny for pounds);
    without a currency, and in rials, whole units (app.core.money.tax_on).
    ``half_even``: a rial invoice issued before issue #2 (``half_even_vat``)."""
    if not taxable:
        return 0
    rate = float(tax_rate or 0)
    if rate <= 0:
        return 0
    return tax_on(line_total, rate, currency, half_even=half_even)


def half_even_vat(inv) -> bool:
    """Whether ``inv`` (an invoice or quote) was issued with its rial VAT
    rounded half to even, before issue #2, and so keeps that VAT
    (app.core.money.issued_half_even)."""
    return issued_half_even(
        inv.amount, [(it.line_total, it.tax_rate, it.taxable) for it in (inv.items or [])], inv.currency)


def _invoice_tax(inv: Invoice) -> tuple[int, set[float]]:
    """(tax_total, set of rates used) for one invoice's taxable lines."""
    total = 0
    rates: set[float] = set()
    old = half_even_vat(inv)
    for it in inv.items or []:
        t = _line_tax(it.line_total, it.tax_rate, it.taxable, inv.currency, old)
        if t and it.taxable and float(it.tax_rate or 0) > 0:
            rates.add(float(it.tax_rate))
        total += t
    return total, rates


def _notional_tax(line_total, tax_rate, currency: str | None = None, half_even: bool = False):
    rate = float(tax_rate or 0)
    if rate <= 0:
        return 0
    return tax_on(line_total, rate, currency, half_even=half_even)


def _allocate(total, weights: dict, places: int) -> dict:
    """``total`` split pro rata over ``weights``, each part half-up to
    ``places``; the rounding left over goes to the largest weight, so the parts
    add up to ``total`` exactly."""
    from app.services.tax_ir import _share
    whole = sum(weights.values())
    if not whole:
        return {}
    parts = {k: _share(w, whole, total, places) for k, w in weights.items()}
    biggest = max(weights, key=lambda k: weights[k])
    parts[biggest] = plain(to_decimal(parts[biggest]) + to_decimal(total)
                           - sum(to_decimal(p) for p in parts.values()))
    return parts


def default_period_start(db: Session, today: date) -> date:
    """Start of the current VAT period, the default for a tax summary: the
    Jalali season (Farvardin/Tir/Mehr/Dey 1) for an Iranian company — the
    period its VAT return covers (app/services/tax_ir.py) — and the calendar
    quarter otherwise."""
    from app.services.locale_service import get_reporting_locale
    if get_reporting_locale(db) == "ir":
        from app.services.tax_ir import season_of
        return season_of(today).start
    return date(today.year, ((today.month - 1) // 3) * 3 + 1, 1)


# The currency a book with no base currency set keeps its accounts in, by its
# reporting locale. Omani and Emirati books have no locale of their own: their
# country is their base currency (app/services/locale_service.py).
_LOCALE_CURRENCIES = {"uk": "GBP", "ir": "IRR"}


def summary_currency(db: Session, currency: str | None = None) -> str:
    """The currency a tax summary is in: the one asked for, else the book's
    base currency — the only one the VAT returns count (app/services/uk_mtd/
    vat.py, tax_ir.py) — else its reporting locale's (pounds for a UK book, as
    its VAT return assumes). Invoices in any other currency are left out and
    listed, never added to these figures unconverted (issue #54)."""
    if currency and currency.strip():
        return currency.strip().upper()
    from app.services.fx_service import DEFAULT_REPORTING_CURRENCY, configured_base_currency
    from app.services.locale_service import get_reporting_locale
    base = configured_base_currency(db)
    if base:
        return base.upper()
    return _LOCALE_CURRENCIES.get(get_reporting_locale(db), DEFAULT_REPORTING_CURRENCY)


def compute_tax_summary(
    db: Session,
    from_date: date,
    to_date: date,
    currency: str | None = None,
) -> dict[str, Any]:
    """Output/input/net tax for invoices issued in [from_date, to_date].

    Counts recognised invoices (excludes draft/canceled), less the VAT inside
    the reduction credit notes dated in the period — netted as the UK VAT
    return nets them (app/services/uk_mtd/vat.py). Returns the figures,
    the distinct rates seen (the assumptions used), and the mandatory caveat.
    """
    q = (
        select(Invoice)
        .where(
            Invoice.issue_date >= from_date,
            Invoice.issue_date <= to_date,
            Invoice.status.in_(["issued", "partially_paid", "paid", "credited"]),
        )
        .options(selectinload(Invoice.items))
    )
    currency = summary_currency(db, currency)
    invoices = []
    # invoices in another currency: left out of the figures, listed as the VAT returns list them
    other_currency: list[dict[str, Any]] = []
    for inv in db.execute(q).scalars().all():
        if (inv.currency or currency).upper() == currency:
            invoices.append(inv)
        elif inv.kind in ("sales", "purchase"):
            other_currency.append({"number": inv.number, "kind": inv.kind, "currency": inv.currency,
                                   "amount": plain(inv.amount or 0), "tax": _invoice_tax(inv)[0]})

    output_tax = 0
    input_tax = 0
    sales_count = 0
    purchase_count = 0
    rates: set[float] = set()
    # Breakdowns (§7.3, §7.6): by tax treatment and by the rate actually applied.
    by_treatment: dict[str, dict[str, int]] = {}
    by_rate: dict[str, dict[str, int]] = {}
    reverse_charge_notional = 0
    jurisdictions: set[str] = set()

    def _bucket(d: dict[str, dict[str, int]], key: str, side: str, amount: int) -> None:
        slot = d.setdefault(key, {"output": 0, "input": 0, "base": 0})
        slot[side] += amount

    for inv in invoices:
        tax, inv_rates = _invoice_tax(inv)
        old = half_even_vat(inv)
        rates |= inv_rates
        side = "output" if inv.kind == "sales" else "input"
        if inv.kind == "sales":
            output_tax += tax
            sales_count += 1
        elif inv.kind == "purchase":
            input_tax += tax
            purchase_count += 1

        for it in inv.items or []:
            treatment = (getattr(it, "tax_treatment", "standard") or "standard")
            code = getattr(it, "tax_code", None)
            if code and "_" in code:
                jurisdictions.add(code.split("_", 1)[0])
            base = plain(it.line_total or 0)
            _bucket(by_treatment, treatment, "base", base)
            if treatment == "standard" and it.taxable:
                t = _line_tax(it.line_total, it.tax_rate, it.taxable, inv.currency, old)
                _bucket(by_treatment, treatment, side, t)
                _bucket(by_rate, f"{float(it.tax_rate or 0):g}", side, t)
                _bucket(by_rate, f"{float(it.tax_rate or 0):g}", "base", base)
            elif treatment == "reverse_charge":
                # Cross-border B2B: customer self-accounts. Notional output AND
                # input that net to zero — recorded/labelled, never added to net.
                notional = _notional_tax(it.line_total, it.tax_rate, inv.currency, old)
                _bucket(by_treatment, treatment, "output", notional)
                _bucket(by_treatment, treatment, "input", notional)
                reverse_charge_notional += notional

    # Reduction credit notes dated in the period give back their share of the
    # credited invoice's VAT (and the rest off its ex-VAT base), exactly as
    # boxes 1/4 and 6/7 of the VAT return net them: the share is the note's
    # amount × the invoice's standard-rated VAT / its gross, to the currency's
    # places. A note posted with a journal entry gives back the VAT that entry
    # reversed (cumulative, so notes crediting an invoice in full give back
    # exactly its VAT — issue #39), as the returns read it. The breakdowns get
    # the same figures, spread over the invoice's rates and treatments.
    from app.services.credit_note_vat import on_live_invoice, posted_vats
    from app.services.tax_ir import _share
    cq = select(CreditNote).where(CreditNote.date >= from_date, CreditNote.date <= to_date,
                                  CreditNote.note_type == "reduction", on_live_invoice())
    cq = cq.where(CreditNote.currency == currency)
    notes = db.execute(cq).scalars().all()
    posted = posted_vats(db, notes)
    for cn in notes:
        inv = db.get(Invoice, cn.invoice_id) if cn.invoice_id else None
        if inv is None or inv.kind not in ("sales", "purchase"):
            continue  # no invoice to take VAT back from (the return takes none either)
        side = "output" if inv.kind == "sales" else "input"
        places = exponent(cn.currency or inv.currency)
        amount = plain(cn.amount or 0)
        old = half_even_vat(inv)
        items = list(inv.items or [])
        rate_vat: dict[str, Any] = {}
        treatment_base: dict[str, Any] = {}
        # the standard base by rate; None: standard lines not taxed, outside by_rate
        rate_base: dict[Any, Any] = {}
        inv_base = inv_vat = 0
        for it in items:
            total = plain(it.line_total or 0)
            inv_base += total
            treatment = (getattr(it, "tax_treatment", "standard") or "standard")
            treatment_base[treatment] = treatment_base.get(treatment, 0) + total
            if treatment == "standard":
                rkey = f"{float(it.tax_rate or 0):g}" if it.taxable else None
                rate_base[rkey] = rate_base.get(rkey, 0) + total
                t = _line_tax(total, it.tax_rate, it.taxable, inv.currency, old)
                if t:
                    key = f"{float(it.tax_rate or 0):g}"
                    rate_vat[key] = rate_vat.get(key, 0) + t
                    inv_vat += t
        if not items:
            inv_base = plain(inv.amount or 0)
        vat = posted[cn.id] if cn.id in posted else _share(inv_vat, inv_base + inv_vat, amount, places)
        if side == "output":
            output_tax -= vat
        else:
            input_tax -= vat
        if vat:
            _bucket(by_treatment, "standard", side, -vat)
            for key, part in _allocate(vat, rate_vat, places).items():
                _bucket(by_rate, key, side, -part)
        for key, part in _allocate(plain(to_decimal(amount) - to_decimal(vat)), treatment_base, places).items():
            _bucket(by_treatment, key, "base", -part)
            if key == "standard":
                for rkey, rpart in _allocate(part, rate_base, places).items():
                    if rkey is not None:
                        _bucket(by_rate, rkey, "base", -rpart)

    rates_sorted = sorted(rates)
    if rates_sorted:
        assumptions = (
            "Rates applied as recorded per invoice line: "
            + ", ".join(f"{r:g}%" for r in rates_sorted)
            + ". Only lines marked taxable are included."
        )
    else:
        assumptions = "No tax rates were recorded on invoices in this period."

    return {
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "currency": currency,
        "output_tax": output_tax,
        "input_tax": input_tax,
        "net_tax": output_tax - input_tax,
        "sales_invoice_count": sales_count,
        "purchase_invoice_count": purchase_count,
        "rates": rates_sorted,
        "by_treatment": by_treatment,
        "by_rate": by_rate,
        "reverse_charge_notional": reverse_charge_notional,
        "jurisdictions": sorted(jurisdictions),
        "other_currency": other_currency,
        "assumptions": assumptions,
        "caveat": TAX_CAVEAT,
    }
