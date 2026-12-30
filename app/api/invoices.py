from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import io
import uuid
from datetime import date, timedelta
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from sqlalchemy import func, select
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session, object_session, selectinload

from app.api.entity_guard import assert_entity as _assert_entity
from app.core.http_headers import content_disposition
from app.db.session import get_db
from app.models.account import Account
from app.models.credit_note import CreditNote
from app.models.entity import Entity, TransactionEntity
from app.models.invoice import VOID_STATUSES, Invoice
from app.models.invoice_item import InvoiceItem
from app.models.payment import Payment
from app.models.transaction import Transaction, TransactionLine
from app.schemas.invoice import (
    CreditApply,
    CreditNoteCreate,
    CreditNoteRead,
    CreditRefund,
    InvoiceCreate,
    InvoiceOCRResult,
    InvoiceRead,
    InvoiceTimelineEvent,
    InvoiceUpdate,
    MarkInvoicePaidRequest,
    PaymentCreate,
    PaymentRead,
)
from app.services.account_resolver import AccountResolutionError, resolve_account_code
from app.services.audit_service import log_audit_event
from app.services.ledger_posting import assert_amount_places, default_currency
from app.services.ocr_extract import OCRExtractError, extract_from_attachment
from app.services.book_text import bt
from app.core.money import plain, quantize, round_amount, to_decimal, grouped
from app.services import tax_service
from app.services.documents.formatting import fmt_amount

router = APIRouter(prefix="/invoices", tags=["invoices"])
OCR_UPLOAD_DIR = Path(__file__).resolve().parents[1] / "uploads" / "invoice_imports"
MAX_IMPORT_SIZE_BYTES = 10 * 1024 * 1024
ALLOWED_IMPORT_TYPES = {"image/jpeg", "image/png", "image/webp", "application/pdf"}


def _validate_kind(kind: str) -> str:
    v = (kind or "").strip().lower()
    if v not in ("sales", "purchase"):
        raise HTTPException(status_code=400, detail="Invoice kind must be 'sales' or 'purchase'.")
    return v


def _validate_status(status: str) -> str:
    v = (status or "").strip().lower()
    if v not in ("draft", "issued", "partially_paid", "paid", "canceled", "voided"):
        raise HTTPException(status_code=400, detail="Invalid invoice status.")
    return v


def _line_tax(line_total, tax_rate, taxable: bool, currency: str | None = None, half_even: bool = False):
    """Tax on one line: ``line_total * rate/100`` for taxable lines, 0 for
    exempt lines — to the currency's places, half-up (£19.99 at 20% is £4.00,
    it was £4 of whole pounds; docs/PLAN_PENCE.md). Without a currency, and in
    rials, whole units, half-up too (5 rials at 10% is 1, issue #2) — but a
    rial invoice issued before keeps its half-to-even VAT (``half_even``)."""
    return tax_service._line_tax(line_total, tax_rate, taxable, currency, half_even)


def _tax_breakdown(inv: Invoice) -> tuple[int, int, int]:
    """(subtotal, tax_total, grand_total) for an invoice from its line items.

    Tax applies per line, only to taxable lines (mixed taxable/exempt is
    handled naturally). An invoice with no items has no tax: subtotal ==
    grand_total == its stored amount.
    """
    items = list(inv.items or [])
    if not items:
        amount = plain(inv.amount or 0)
        return amount, 0, amount
    subtotal = sum(plain(it.line_total or 0) for it in items)
    # a rial invoice issued before issue #2 reads with the VAT its amount and entries were made with
    old = tax_service.half_even_vat(inv)
    tax_total = sum(_line_tax(it.line_total, it.tax_rate, it.taxable, inv.currency, old) for it in items)
    return subtotal, tax_total, subtotal + tax_total


def _invoice_totals(db: Session, inv: Invoice) -> tuple[int, int, int]:
    """Return (amount_paid, credited, balance_due) for an invoice, where
    credited counts only credit notes that reduce the invoice (note_type
    'reduction'), not standalone overpayment credits. balance_due is clamped
    to >= 0 (overpayment surfaces as a separate entity credit, never a
    negative due)."""
    paid = plain(
        db.execute(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.invoice_id == inv.id)
        ).scalar()
        or 0
    )
    credited = plain(
        db.execute(
            select(func.coalesce(func.sum(CreditNote.amount), 0)).where(
                CreditNote.invoice_id == inv.id, CreditNote.note_type == "reduction"
            )
        ).scalar()
        or 0
    )
    return _totals_from(inv, paid, credited)


def _totals_from(inv: Invoice, paid: int, credited: int) -> tuple[int, int, int]:
    """(amount_paid, credited, balance_due) from the invoice's payment and
    reduction sums — the arithmetic of _invoice_totals, for one invoice or a
    whole list read in a few grouped queries."""
    amount = plain(inv.amount or 0)
    balance_due = max(0, amount - paid - credited)
    # amount_paid is what settled THIS invoice; anything above it is the
    # customer's credit / supplier advance (booked separately at payment time)
    # and is reported as `overpaid`, not folded into amount_paid (QA 3.2).
    paid = min(paid, max(0, amount - credited))
    # Legacy reconciliation: invoices marked paid under the old flow have no
    # Payment rows, so the new calc would show a full open balance that
    # contradicts the status. Treat a 'paid' invoice as fully settled.
    if inv.status == "paid" and balance_due > 0:
        paid = amount - credited
        balance_due = 0
    # Voided/canceled invoices have no open balance — their recognition (and
    # payments) are reversed; they must not show as receivable/payable.
    if inv.status in ("voided", "canceled"):
        balance_due = 0
    return paid, credited, balance_due


def _recompute_status(inv: Invoice, paid: int, credited: int, balance_due: int) -> None:
    """issued → partially_paid → paid from what settled it. A credit note is
    not a payment: an invoice credited in part and paid nothing is still
    issued (with its credit shown), and one credited in full with nothing paid
    is ``credited`` (it read "partially paid": deep browser test, 2026-10-02,
    finding #44). Leaves draft/canceled/voided untouched."""
    if inv.status in ("draft", "canceled", "voided"):
        return
    if (inv.amount or 0) <= 0:
        return
    if balance_due <= 0:
        inv.status = "paid" if paid > 0 else "credited"
    elif paid > 0:
        inv.status = "partially_paid"
    else:
        inv.status = "issued"


def _overpayment(db: Session, inv: Invoice) -> int:
    """Payments received beyond the invoice amount (net of reductions)."""
    raw = plain(db.execute(select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.invoice_id == inv.id)).scalar() or 0)
    credited = plain(db.execute(select(func.coalesce(func.sum(CreditNote.amount), 0)).where(
        CreditNote.invoice_id == inv.id, CreditNote.note_type == "reduction")).scalar() or 0)
    return max(0, raw - max(0, plain(inv.amount or 0) - credited))


def _to_read(row: Invoice, pre: dict | None = None) -> InvoiceRead:
    """An invoice for the API. ``pre`` carries its sums and credits when a list
    read them for every row at once (_to_read_many)."""
    data = InvoiceRead.model_validate(row)
    data.pdf_url = f"/invoices/{row.id}/pdf"
    subtotal, tax_total, grand_total = _tax_breakdown(row)
    data.subtotal = subtotal
    data.tax_total = tax_total
    data.grand_total = grand_total
    if pre is not None:
        paid, credited, balance_due = _totals_from(row, pre["paid"], pre["credited"])
        data.amount_paid, data.credited, data.balance_due = paid, credited, balance_due
        data.overpaid = max(0, pre["paid"] - max(0, plain(row.amount or 0) - pre["credited"]))
        data.credit_available = pre["credit_available"]
        data.party_credit = pre["party_credit"]
        return data
    db = object_session(row)
    if db is not None:
        paid, credited, balance_due = _invoice_totals(db, row)
        data.amount_paid = paid
        data.credited = credited
        data.balance_due = balance_due
        data.overpaid = _overpayment(db, row)
        from app.services import credits
        data.credit_available = credits.total(credits.for_invoice(db, row.id))
        data.party_credit = credits.total(credits.for_party(db, row.entity_id, row.kind, row.currency))
    return data


_CHUNK = 5000  # ids per IN list — psycopg caps a statement at 65,535 parameters


def _sums_for(db: Session, ids: list) -> tuple[dict, dict]:
    """Payment and reduction sums of many invoices: id → paid, id → credited."""
    paid: dict = {}
    reduced: dict = {}
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        paid.update(db.execute(select(Payment.invoice_id, func.coalesce(func.sum(Payment.amount), 0))
                               .where(Payment.invoice_id.in_(part)).group_by(Payment.invoice_id)).all())
        reduced.update(db.execute(select(CreditNote.invoice_id, func.coalesce(func.sum(CreditNote.amount), 0))
                                  .where(CreditNote.invoice_id.in_(part), CreditNote.note_type == "reduction")
                                  .group_by(CreditNote.invoice_id)).all())
    return paid, reduced


def totals_for(db: Session, rows: list[Invoice]) -> dict:
    """(amount_paid, credited, balance_due) of many invoices in two queries."""
    if not rows:
        return {}
    paid, reduced = _sums_for(db, [r.id for r in rows])
    return {r.id: _totals_from(r, plain(paid.get(r.id, 0) or 0), plain(reduced.get(r.id, 0) or 0)) for r in rows}


def _to_read_many(db: Session, rows: list[Invoice]) -> list[InvoiceRead]:
    """Every invoice of a list at once: its payment and reduction sums, the
    credit it gave rise to and its party's credit, in a few grouped queries.
    Row by row it was about eight queries each — the Invoices page took 12.7 s
    and 25,171 queries on a year of books (performance pass, 2026-10-06)."""
    from app.services import credits
    ids = [r.id for r in rows]
    if not ids:
        return []
    paid, reduced = _sums_for(db, ids)
    own = credits.by_invoice(db, ids)
    party = credits.by_party(db, {r.entity_id for r in rows if r.entity_id})
    return [_to_read(r, {
        "paid": plain(paid.get(r.id, 0) or 0), "credited": plain(reduced.get(r.id, 0) or 0),
        "credit_available": own.get(r.id, 0),
        "party_credit": party.get((r.entity_id, r.kind, (r.currency or "").upper()), 0) if r.entity_id else 0,
    }) for r in rows]


def _post_entry(
    db: Session,
    *,
    on: date,
    reference: str | None,
    description: str | None,
    currency: str,
    lines: list[tuple[str, int, int, str | None]],
    entity_links: list[tuple[UUID, str]] | None = None,
    audit_detail: str | None = None,
) -> Transaction:
    """Post one balanced journal entry (lines = [(account_code, debit, credit,
    line_description)]) with entity links and an audit-log row. Validates the
    entry balances and that every account exists."""
    total_dr = sum(d for _, d, _c, _ld in lines)
    total_cr = sum(c for _, _d, c, _ld in lines)
    if total_dr != total_cr:
        raise HTTPException(status_code=400, detail=f"Entry not balanced: DR {total_dr} != CR {total_cr}.")
    if total_dr <= 0:
        raise HTTPException(status_code=400, detail="Entry has zero amount.")

    # Block posting into a closed period (invoice recognition, payments,
    # credit notes all route through here).
    from app.services.period_service import assert_period_open
    assert_period_open(db, on)

    txn = Transaction(
        date=on,
        reference=(reference or None),
        description=(description or None),
        currency=default_currency(db, currency),
    )
    db.add(txn)
    db.flush()
    for code, debit, credit, line_desc in lines:
        acc = db.execute(select(Account).where(Account.code == code)).scalars().one_or_none()
        if not acc:
            raise HTTPException(status_code=400, detail=f"Account not found: {code}")
        db.add(TransactionLine(
            transaction_id=txn.id, account_id=acc.id,
            debit=plain(debit), credit=plain(credit), line_description=line_desc,
        ))
    for ent_id, role in (entity_links or []):
        if ent_id:
            db.add(TransactionEntity(transaction_id=txn.id, entity_id=ent_id, role=role))
    db.flush()
    log_audit_event(
        db, action="create", entity_type="transaction", entity_id=str(txn.id),
        detail=audit_detail,
    )
    return txn


def _recognize_invoice(db: Session, inv: Invoice) -> None:
    """Post the AR/AP recognition entry for an issued invoice, once. Sales:
    DR trade debtors / CR revenue. Purchase: DR expense / CR trade creditors.
    Links the recognition transaction to the invoice."""
    if inv.transaction_id is not None or inv.status in ("draft", "canceled"):
        return
    amount = plain(inv.amount or 0)
    if amount <= 0:
        return
    # grand_total drives the AR/AP leg; the subtotal/tax split feeds the
    # revenue/expense and VAT legs. amount == grand_total (kept in sync on
    # create/update), so net + tax always reconciles to amount.
    subtotal, tax_total, grand_total = _tax_breakdown(inv)
    from app.services import inventory_ledger
    stock = inventory_ledger.stock_lines(db, inv)        # lines that move stock (docs/PLAN_INVENTORY_GL.md)
    if stock and inv.kind == "purchase":
        inventory_ledger.assert_rate_known(db, inv)      # before anything posts
    if inv.kind == "sales":
        ar = resolve_account_code(db, "ar")
        rev = resolve_account_code(db, "revenue")
        lines = [
            (ar, grand_total, 0, bt(db, "inv_receivable", number=inv.number)),
            (rev, 0, subtotal, bt(db, "inv_revenue", number=inv.number)),
        ]
        if tax_total > 0:
            lines.append((resolve_account_code(db, "vat_output"), 0, tax_total, bt(db, "inv_vat_out", number=inv.number)))
        role = "client"
    else:
        exp = resolve_account_code(db, "expense")
        ap = resolve_account_code(db, "ap")
        # a stock line's cost goes to stock, one journal line each; the rest is expense as before
        stock_code = resolve_account_code(db, "inventory") if stock else None
        to_stock = [(stock_code, plain(it.line_total or 0), 0, bt(db, "bill_stock", number=inv.number, item=it.product_name))
                    for it in stock if plain(it.line_total or 0) > 0]
        expense = subtotal - sum(dr for _c, dr, _cr, _d in to_stock)
        lines = [
            *to_stock,
            *([(exp, expense, 0, bt(db, "bill_expense", number=inv.number))] if expense or not to_stock else []),
            (ap, 0, grand_total, bt(db, "bill_payable", number=inv.number)),
        ]
        if tax_total > 0:
            lines.append((resolve_account_code(db, "vat_input"), tax_total, 0, bt(db, "bill_vat_in", number=inv.number)))
        role = "supplier"
    txn = _post_entry(
        db, on=inv.issue_date, reference=inv.number,
        description=(inv.description or bt(db, "inv_issued" if inv.kind == "sales" else "bill_issued", number=inv.number)),
        currency=inv.currency,
        lines=lines,
        entity_links=[(inv.entity_id, role)] if inv.entity_id else [],
        audit_detail=f"AR/AP recognition for invoice {inv.number}",
    )
    inv.transaction_id = txn.id
    if stock:
        inventory_ledger.record_invoice(db, inv, stock, txn)
        inventory_ledger.sync(db)


def _resolve_bank_code(db: Session, code: str | None) -> str:
    """The bank/cash account for a payment or a refund: the locale's bank account,
    or one named, which must be a bank or cash account. Any account was taken,
    so a refund could be posted against capital or an expense, and a code that
    didn't exist fell back to the bank in silence (security review, 2026-10-06)."""
    c = (code or "").strip()
    if not c:
        return resolve_account_code(db, "bank")
    if db.execute(select(Account.id).where(Account.code == c)).first() is None:
        raise HTTPException(status_code=422, detail=f"There is no account {c}.")
    from app.services.statement_import import bank_account_choices
    roots = {b["code"] for b in bank_account_choices(db)}
    # where money or a cheque can land: a bank or cash account, petty cash, or the
    # cheque accounts (a received cheque pays an invoice into اسناد دریافتنی)
    for role in ("bank", "cash", "petty_cash", "notes_receivable", "cheques_in_collection", "notes_payable"):
        try:
            roots.add(resolve_account_code(db, role))
        except AccountResolutionError:
            pass
    from app.services.chart_codes import class_of                  # under a root by class (AN2)
    if not any(r and (c == r or c.startswith(r) or (class_of(c) or "").startswith(class_of(r) or r)) for r in roots):
        raise HTTPException(status_code=422, detail=f"Account {c} isn't a bank, cash or cheque account.")
    return c


def _build_invoice_items(
    payload_items: list, invoice_id: UUID,
    db: Session | None = None, on_date: date | None = None, currency: str | None = None,
    *, check_tax: bool = True,
) -> tuple[list[InvoiceItem], int]:
    """Build InvoiceItem rows. Returns (rows, grand_total) where grand_total =
    Σ line_total + Σ per-line tax (only ``standard``-treatment lines charge tax),
    so the invoice's ``amount`` stays equal to the tax-inclusive grand total.

    Tax rate resolution (§7.6): a line with a ``tax_code`` takes the rate in
    effect for it on ``on_date`` (the invoice date), whatever ``tax_rate`` it
    sent (#93); ``tax_rate`` counts only when the code has no rate then.
    Treatment (§7.3): zero_rated / exempt / reverse_charge charge no output tax;
    the resolved rate is still stored (for reverse-charge notional reporting).

    A line's rate must be one in force in the company's country on that date,
    and its treatment one that country has (#1); ``check_tax=False`` only for
    reading a stored template back."""
    from app.services.tax_rate_service import (
        CODE_TREATMENTS, JURISDICTION_NAMES, JURISDICTION_TREATMENTS, LOCALE_JURISDICTION, OWN_CODES_ONLY,
        TREATMENT_NAMES, TREATMENTS, code_jurisdiction, rates_in_force, standard_vat_code, tax_rate_for,
    )

    rows: list[InvoiceItem] = []
    subtotal = 0
    tax_total = 0
    cur = currency or (default_currency(db, None) if db is not None else None)
    # a standard-rated line sent with neither a code nor a rate takes this (#122);
    # also when only reading a template back, so its total is what it bills
    std_code = None
    if db is not None and on_date is not None and payload_items:
        std_code = standard_vat_code(db)
        if std_code and tax_rate_for(db, std_code, on_date) is None:
            std_code = None
    juris = valid_rates = None
    if check_tax and db is not None and on_date is not None and payload_items:
        from app.services.locale_service import get_reporting_locale
        juris = LOCALE_JURISDICTION.get(get_reporting_locale(db))
        valid_rates = rates_in_force(db, juris, on_date) if juris else None
    for raw in payload_items or []:
        qty = float(raw.quantity or 0)
        if qty <= 0:
            continue
        unit_price = plain(raw.unit_price or 0)
        if raw.line_total is not None:
            if cur:
                assert_amount_places(cur, [raw.line_total])
            line_total = max(0, plain(raw.line_total))
        elif cur is None:
            exact = to_decimal(repr(qty)) * to_decimal(unit_price)   # whole units, half-up (#24)
            line_total = max(0, int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP)))
        else:
            # to the currency's places, half-up: 3 × £19.99 is £59.97, 1 × 2.5 rials is 3 (#24)
            line_total = max(0, round_amount(to_decimal(repr(qty)) * to_decimal(unit_price), cur))

        treatment = (getattr(raw, "tax_treatment", "standard") or "standard").strip().lower()
        if treatment not in TREATMENTS:
            treatment = "standard"
        tax_code = (getattr(raw, "tax_code", None) or None)
        sent_rate = getattr(raw, "tax_rate", None)
        rate_sent = sent_rate is not None
        tax_rate = float(sent_rate or 0)
        # A standard-rated line sent with neither a code nor a rate is billed at
        # the country's standard rate, not 0% (#122); a rate of 0 sent is kept.
        if (std_code and not tax_code and not rate_sent and treatment == "standard"
                and bool(getattr(raw, "taxable", True))):
            tax_code = std_code
        # The code decides the rate as of the invoice date; a rate sent with it is
        # only used when the code has none then (#93: UK_VAT_ZERO sent with 20 billed 20%).
        if tax_code and db is not None and on_date is not None:
            derived = tax_rate_for(db, tax_code, on_date)
            if derived is not None:
                tax_rate = float(derived)
            if juris in OWN_CODES_ONLY:
                # another country's code, or one not yet in force (Oman's food
                # zero rating starts 1 Oct 2026): refused, not billed at a guess
                if code_jurisdiction(db, tax_code) != juris:
                    raise HTTPException(status_code=422, detail=(
                        f"Tax code {tax_code} doesn't belong to {JURISDICTION_NAMES[juris]}."))
                if derived is None:
                    raise HTTPException(status_code=422, detail=(
                        f"Tax code {tax_code} isn't in force in {JURISDICTION_NAMES[juris]} on the invoice date."))
        if tax_code in CODE_TREATMENTS:
            treatment = CODE_TREATMENTS[tax_code]
        if juris and treatment not in JURISDICTION_TREATMENTS.get(juris, TREATMENTS):
            raise HTTPException(status_code=422, detail=(
                f"{TREATMENT_NAMES[treatment]} doesn't apply in {JURISDICTION_NAMES[juris]}."))
        # none set up for the country (or the date): nothing to check against
        if valid_rates and tax_rate != 0 and Decimal(repr(tax_rate)) not in valid_rates:
            shown = ", ".join(f"{r:f}" for r in valid_rates)
            raise HTTPException(status_code=422, detail=(
                f"VAT rate {Decimal(repr(tax_rate)).normalize():f}% isn't valid in {JURISDICTION_NAMES[juris]} on the invoice date. "
                f"Valid rates (%): {shown}."))
        # Only a standard-treatment line actually charges output tax. The
        # explicit `taxable=False` flag still forces a line exempt.
        explicit_taxable = bool(getattr(raw, "taxable", True))
        charges_tax = explicit_taxable and treatment == "standard"

        subtotal += line_total
        tax_total += _line_tax(line_total, tax_rate, charges_tax, cur)
        rows.append(
            InvoiceItem(
                invoice_id=invoice_id,
                product_name=raw.product_name.strip(),
                quantity=qty,
                unit_price=max(0, unit_price),
                unit_cost=(plain(raw.unit_cost) if raw.unit_cost is not None else None),
                line_total=line_total,
                tax_rate=tax_rate,
                taxable=charges_tax,
                tax_code=tax_code,
                tax_treatment=treatment,
                description=(raw.description or "").strip() or None,
                inventory_item_id=raw.inventory_item_id,
                sstid=getattr(raw, "sstid", None),
                mu=((getattr(raw, "mu", None) or "").strip() or None),
            )
        )
    return rows, subtotal + tax_total


def _safe_invoice_number(raw: str | None) -> str:
    text = (raw or "").strip().upper()
    text = "".join(ch for ch in text if ch.isalnum() or ch in ("-", "_", "/"))
    if len(text) >= 3 and any(ch.isdigit() for ch in text):
        return text[:120]
    return f"INV-OCR-{date.today().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"


def _parse_yyyy_mm_dd(raw: str | None) -> date | None:
    if not raw:
        return None
    t = str(raw).strip().replace("/", "-")
    try:
        return date.fromisoformat(t[:10])
    except ValueError:
        return None


def _guess_kind_from_text(raw_text: str, default_kind: str) -> str:
    t = (raw_text or "").lower()
    if any(k in t for k in ("bill", "purchase", "supplier", "expense", "payable")):
        return "purchase"
    if any(k in t for k in ("invoice", "sales", "revenue", "receivable", "customer")):
        return "sales"
    return default_kind


def _find_or_create_party(db: Session, kind: str, name: str | None) -> UUID | None:
    clean = (name or "").strip()
    if not clean:
        return None
    typ = "client" if kind == "sales" else "supplier"
    from app.utils.text import fold_fa, fold_sql
    existing = db.execute(select(Entity).where(Entity.type == typ, fold_sql(Entity.name).ilike(fold_fa(clean)))).scalars().first()
    if existing:
        return existing.id
    row = Entity(type=typ, name=clean)
    db.add(row)
    db.flush()
    return row.id


@router.get("", response_model=list[InvoiceRead])
def list_invoices(
    db: Session = Depends(get_db),
    status: str | None = Query(None),
    kind: str | None = Query(None, description="Filter by kind: sales | purchase"),
) -> list[InvoiceRead]:
    q = select(Invoice).options(selectinload(Invoice.items)).order_by(Invoice.issue_date.desc(), Invoice.created_at.desc())
    if status:
        q = q.where(Invoice.status == status.strip().lower())
    if kind:
        q = q.where(Invoice.kind == kind.strip().lower())
    rows = db.execute(q).scalars().all()
    return _to_read_many(db, list(rows))


@router.post("/ocr-import", response_model=InvoiceOCRResult)
async def ocr_import_invoice(
    file: UploadFile = File(...),
    kind: str = Form("sales"),
    create: bool = Form(False),
    issue_date: date | None = Form(None),
    due_date: date | None = Form(None),
    entity_id: UUID | None = Form(None),
    description: str | None = Form(None),
    db: Session = Depends(get_db),
) -> InvoiceOCRResult:
    k = _validate_kind(kind)
    _assert_entity(db, entity_id)
    content_type = (file.content_type or "").strip().lower()
    if content_type not in ALLOWED_IMPORT_TYPES:
        raise HTTPException(status_code=400, detail="Unsupported file type. Use JPG, PNG, WEBP, or PDF.")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="File is empty.")
    if len(raw) > MAX_IMPORT_SIZE_BYTES:
        raise HTTPException(status_code=400, detail="File too large. Max size is 10 MB.")
    from app.core.file_validation import validate_file_magic
    validate_file_magic(raw, content_type)  # the label must match the bytes
    from app.services.ai_usage import guard_ai_request
    guard_ai_request(db)

    OCR_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    # Extension from the validated type, never from the client's filename.
    ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
           "application/pdf": ".pdf"}.get(content_type, ".bin")
    path = OCR_UPLOAD_DIR / f"{uuid.uuid4().hex}{ext}"
    path.write_bytes(raw)

    try:
        extracted = await extract_from_attachment(str(path), content_type)
    except OCRExtractError as e:
        raise HTTPException(status_code=400, detail=f"OCR failed: {str(e)}") from e
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    parsed_date = issue_date or _parse_yyyy_mm_dd(extracted.get("date")) or date.today()
    parsed_due = due_date or (parsed_date + timedelta(days=14))
    parsed_kind = _guess_kind_from_text(str(extracted.get("raw_text") or ""), k)
    parsed_amount = plain(extracted.get("amount") or 0)
    parsed_currency = default_currency(db, str(extracted.get("currency") or ""))[:8]
    parsed_ref = _safe_invoice_number(extracted.get("invoice_or_receipt_no"))
    parsed_desc = (description or "").strip() or (
        f"OCR import - {extracted.get('vendor_name')}" if extracted.get("vendor_name") else "OCR imported invoice"
    )

    resolved_entity_id = entity_id
    if resolved_entity_id is None:
        resolved_entity_id = _find_or_create_party(db, parsed_kind, extracted.get("vendor_name"))

    suggested = InvoiceCreate(
        number=parsed_ref,
        kind=parsed_kind,
        issue_date=parsed_date,
        due_date=parsed_due,
        amount=max(0, parsed_amount),
        currency=parsed_currency or "IRR",
        description=parsed_desc,
        entity_id=resolved_entity_id,
        status="issued",
    )

    created_invoice: InvoiceRead | None = None
    if create:
        _assert_due_not_before_issue(suggested.issue_date, suggested.due_date)
        _assert_number_free(db, suggested.number.strip(), suggested.kind, status=suggested.status)
        row = Invoice(
            number=suggested.number.strip(),
            kind=suggested.kind,
            status=suggested.status,
            issue_date=suggested.issue_date,
            due_date=suggested.due_date,
            amount=suggested.amount,
            currency=suggested.currency,
            description=suggested.description,
            entity_id=suggested.entity_id,
        )
        _flush_new_invoice(db, row)
        item_rows, items_total = _build_invoice_items(suggested.items, row.id, db, row.issue_date, row.currency)
        for item in item_rows:
            db.add(item)
        if item_rows:
            row.amount = items_total
        db.commit()
        db.refresh(row)
        created_invoice = _to_read(row)

    return InvoiceOCRResult(
        vendor_name=extracted.get("vendor_name"),
        invoice_or_receipt_no=extracted.get("invoice_or_receipt_no"),
        date=extracted.get("date"),
        amount=extracted.get("amount"),
        currency=extracted.get("currency"),
        confidence=extracted.get("confidence"),
        raw_text=extracted.get("raw_text"),
        suggested=suggested,
        created_invoice=created_invoice,
    )


@router.post("/preview-pdf")
def preview_invoice_pdf(payload: InvoiceCreate, db: Session = Depends(get_db)) -> Response:
    """Render the branded invoice PDF for an UNSAVED draft — no row is persisted
    and no journal is posted. Reuses render_invoice_pdf so the preview is the
    real document. Tenant-scoped (the Bill-To party is looked up in the caller's
    company; a cross-company entity_id just yields no party)."""
    kind = _validate_kind(payload.kind)
    item_rows, items_total = _build_invoice_items(payload.items, uuid.uuid4(), db, payload.issue_date,
                                                  default_currency(db, payload.currency))
    if not item_rows:
        assert_amount_places(default_currency(db, payload.currency), [payload.amount or 0])
    draft = Invoice(
        number=(payload.number or "DRAFT").strip() or "DRAFT",
        kind=kind,
        status=payload.status or "draft",
        issue_date=payload.issue_date,
        due_date=payload.due_date,
        amount=items_total if item_rows else plain(payload.amount or 0),
        currency=default_currency(db, payload.currency),
        description=(payload.description or "").strip() or None,
        entity_id=payload.entity_id,
    )
    # Attach items to the transient instance only (session.autoflush is off, and
    # we never add/flush the draft, so nothing is written).
    draft.items = list(item_rows)
    party = db.get(Entity, payload.entity_id) if payload.entity_id else None
    from app.services.documents import render_invoice_pdf
    pdf = render_invoice_pdf(db, draft, party)
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": content_disposition('invoice-preview.pdf', inline=True)},
    )


def _number_taken(number: str, kind: str, twin_id=None) -> HTTPException:
    if twin_id is not None:
        return HTTPException(status_code=409,
                             detail=f"{kind.capitalize()} invoice number '{number}' already exists (id {twin_id}).")
    # the database's index answered (a race): which invoice holds it isn't known here
    return HTTPException(status_code=409, detail=f"{kind.capitalize()} invoice number '{number}' already exists.")


def _assert_number_free(db: Session, number: str, kind: str, *, exclude_id=None, status: str | None = None) -> None:
    """Invoice numbers are unique per kind (our sales numbering vs suppliers'
    own numbers on purchase invoices may legitimately coincide) among the
    company's live invoices: a voided or canceled one gives its number up.
    The same rule as the database's ``uq_invoices_company_kind_number``
    (review 2026-11-28, scenario CV4), which catches what this check races."""
    if status is not None and status in VOID_STATUSES:
        return
    q = select(Invoice).where(Invoice.number == number, Invoice.kind == kind, Invoice.status.notin_(VOID_STATUSES))
    if exclude_id is not None:
        q = q.where(Invoice.id != exclude_id)
    twin = db.execute(q).scalars().first()
    if twin is not None:
        raise _number_taken(number, kind, twin.id)


def _is_number_clash(err: IntegrityError) -> bool:
    """The unique index on live invoice numbers, as PostgreSQL and SQLite name it."""
    msg = str(getattr(err, "orig", err))
    return "uq_invoices_company_kind_number" in msg or "invoices.company_id, invoices.kind, invoices.number" in msg


def _flush_number(db: Session, row: Invoice) -> None:
    """Write ``row``'s number now; a number another request took in the
    meantime is the same 409 as the check above, not a 500. The session is
    rolled back (a failed flush leaves it unusable), so the caller's unit of
    work ends here."""
    number, kind = row.number, row.kind
    try:
        db.flush()
    except IntegrityError as e:
        db.rollback()
        if _is_number_clash(e):
            raise _number_taken(number, kind) from e
        raise


def _flush_new_invoice(db: Session, row: Invoice) -> None:
    db.add(row)
    _flush_number(db, row)


def _assert_due_not_before_issue(issue: date, due: date) -> None:
    """An invoice can't fall due before it is issued: it was saved and was
    overdue (in aging and reminders) from the moment it was made (#69)."""
    if due < issue:
        raise HTTPException(status_code=422, detail="due_date is before the invoice's issue date.")


def insert_invoice(db: Session, payload: InvoiceCreate) -> Invoice:
    """Validate, insert and (when issued) recognise an invoice — flushed but
    NOT committed, so a caller can create an invoice as part of a larger unit
    of work (quote conversion, recurring invoices) and commit once."""
    kind = _validate_kind(payload.kind)
    number = payload.number.strip()
    if not number:
        raise HTTPException(status_code=422, detail="Invoice number is empty.")
    status = _validate_status(payload.status)
    _assert_due_not_before_issue(payload.issue_date, payload.due_date)
    _assert_number_free(db, number, kind, status=status)
    _assert_entity(db, payload.entity_id)
    row = Invoice(
        number=number,
        kind=kind,
        status=status,
        issue_date=payload.issue_date,
        due_date=payload.due_date,
        amount=plain(payload.amount or 0),
        currency=default_currency(db, payload.currency),
        description=(payload.description or "").strip() or None,
        entity_id=payload.entity_id,
    )
    _flush_new_invoice(db, row)
    item_rows, items_total = _build_invoice_items(payload.items, row.id, db, row.issue_date, row.currency)
    for item in item_rows:
        row.items.append(item)  # populate the relationship so tax breakdown sees them
    if item_rows:
        row.amount = items_total
    else:
        assert_amount_places(row.currency, [row.amount or 0])   # a typed total: no more places than its currency
    db.flush()
    # Recognise AR/AP at issue: DR debtors / CR revenue (sales) or
    # DR expense / CR creditors (purchase). Posts once, links the txn.
    if row.status in ("issued", "partially_paid", "paid", "credited"):
        _recognize_invoice(db, row)
    return row


def suggest_number(db: Session, model, prefix: str, *, kind: str | None = None, start: int = 1001) -> str:
    """Next number in a ``<prefix><digits>`` series: one above the highest
    numeric suffix already used with that prefix (``start`` when none)."""
    q = select(model.number).where(model.number.like(f"{prefix}%"))
    if kind is not None:
        q = q.where(model.kind == kind)
    best = start - 1
    for (num,) in db.execute(q).all():
        if not (num or "").startswith(prefix):  # LIKE treats _ and % in the prefix as wildcards
            continue
        tail = num[len(prefix):]
        if tail.isdigit():
            best = max(best, int(tail))
    return f"{prefix}{best + 1}"


def invoice_number_prefix(db: Session) -> str:
    from app.models.company_profile import CompanyProfile
    prof = db.execute(select(CompanyProfile)).scalars().first()
    return ((prof.invoice_number_prefix if prof else None) or "INV-").strip() or "INV-"


@router.post("", response_model=InvoiceRead, status_code=201)
def create_invoice(payload: InvoiceCreate, db: Session = Depends(get_db)) -> InvoiceRead:
    try:
        row = insert_invoice(db, payload)
        db.commit()
    except DataError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail="Invoice amount is too large for current database schema.") from e
    db.refresh(row)
    return _to_read(row)


def _changed_fields(row: Invoice, sent: dict, keys: tuple[str, ...], *, default_ccy: str = "") -> set[str]:
    """The fields of ``keys`` a PATCH really changes — the edit dialog re-sends
    unchanged ones. ``items`` counts as changed whenever it is sent. An old row
    with no currency reads as ``default_ccy`` (the books' own)."""
    current = {"number": row.number, "kind": row.kind, "status": row.status, "issue_date": row.issue_date,
               "amount": plain(row.amount or 0), "entity_id": row.entity_id,
               "currency": (row.currency or default_ccy or "").upper()}
    touched = set()
    for key in keys:
        new_val = sent.get(key)
        if new_val is None:
            continue
        if key == "items":
            touched.add(key)
            continue
        if key == "currency":
            new_val = new_val.strip().upper()
        elif key in ("kind", "status"):
            new_val = new_val.strip().lower()
        elif key == "number":
            new_val = new_val.strip()
        if new_val != current[key]:
            touched.add(key)
    return touched


@router.patch("/{invoice_id}", response_model=InvoiceRead)
def update_invoice(invoice_id: UUID, payload: InvoiceUpdate, db: Session = Depends(get_db)) -> InvoiceRead:
    row = db.execute(select(Invoice).where(Invoice.id == invoice_id).options(selectinload(Invoice.items))).scalars().one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Invoice not found")
    sent = payload.model_dump(exclude_unset=True)
    if row.moadian_status == "confirmed":
        touched = _changed_fields(row, sent, ("number", "kind", "issue_date", "amount", "entity_id",
                                              "currency", "items"))
        if touched:
            raise HTTPException(
                status_code=409,
                detail=("This invoice is registered in سامانه مؤدیان; its " + ", ".join(sorted(touched))
                        + " can't change. Issue a corrective (اصلاحی) invoice instead."),
            )
    if row.transaction_id is not None:
        # Recognised: its entry is in the books. What the entry was made from
        # can't change under it (the entry would no longer match the invoice),
        # and its status follows the money — Void reverses it, a payment pays
        # it. A PATCH used to change all of that with no re-posting, and
        # status → draft then DELETE removed an issued invoice without the
        # void trail (review 2026-11-16).
        touched = _changed_fields(row, sent, ("kind", "issue_date", "amount", "entity_id", "currency",
                                              "items", "status"), default_ccy=default_currency(db, None))
        if touched:
            changed = ", ".join(sorted(touched))
            raise HTTPException(
                status_code=409,
                detail=(f"This invoice is already in the books, so its {changed} can't change here. Record a "
                        f"payment or a credit note, or void it and issue a new one."),
            )
    if payload.issue_date is not None or payload.due_date is not None:
        _assert_due_not_before_issue(payload.issue_date or row.issue_date, payload.due_date or row.due_date)
    number = row.number
    if payload.number is not None:
        number = payload.number.strip()
        if not number:
            raise HTTPException(status_code=422, detail="Invoice number is empty.")
    kind = _validate_kind(payload.kind) if payload.kind is not None else row.kind
    status = _validate_status(payload.status) if payload.status is not None else row.status
    # A new number, a new kind, or a canceled invoice brought back each claim
    # the number among live invoices (a kind change alone used to skip it).
    claims = (number, kind, status in VOID_STATUSES) != (row.number, row.kind, row.status in VOID_STATUSES)
    if claims:
        _assert_number_free(db, number, kind, exclude_id=row.id, status=status)
    row.number, row.kind, row.status = number, kind, status
    if claims:
        _flush_number(db, row)
    if payload.issue_date is not None:
        row.issue_date = payload.issue_date
    if payload.due_date is not None:
        row.due_date = payload.due_date
    if payload.currency is not None:
        row.currency = payload.currency.strip().upper() or "IRR"
    if payload.amount is not None:
        assert_amount_places(row.currency or default_currency(db, None), [payload.amount])
        if row.items and payload.items is None:
            # An itemised invoice's amount is its lines' grand total (the
            # entry, VAT return and PDF follow it); a different one sent
            # alone made it bill £500 for a £120 line (#92). The edit dialog
            # re-sends the total unchanged, which is fine.
            if plain(payload.amount) not in (_tax_breakdown(row)[2], plain(row.amount or 0)):
                raise HTTPException(status_code=422, detail="This invoice has line items, so its amount is their "
                                                            "total. Change the line items instead.")
        else:
            row.amount = payload.amount
    if payload.description is not None:
        row.description = payload.description.strip() or None
    if payload.entity_id is not None:
        _assert_entity(db, payload.entity_id)
        row.entity_id = payload.entity_id
    if payload.scheduled_payment_date is not None:
        row.scheduled_payment_date = payload.scheduled_payment_date
    if payload.items is not None:
        for item in list(row.items or []):
            db.delete(item)
        row.items.clear()
        item_rows, items_total = _build_invoice_items(payload.items, row.id, db, row.issue_date, row.currency)
        for item in item_rows:
            row.items.append(item)
        if item_rows:
            row.amount = items_total
        db.flush()
    # If this update brings the invoice into an issued state and it hasn't
    # been recognised yet, post the AR/AP recognition entry now.
    if row.status in ("issued", "partially_paid", "paid", "credited"):
        _recognize_invoice(db, row)
    db.commit()
    db.refresh(row)
    return _to_read(row)


@router.delete("/{invoice_id}", status_code=204)
def delete_invoice(invoice_id: UUID, db: Session = Depends(get_db)) -> None:
    """Only a draft can be deleted. An issued invoice has a recognition entry
    (and maybe payments) in the ledger: void it instead, which reverses those
    postings and keeps the trail (security review 2026-09-24 H7)."""
    row = db.get(Invoice, invoice_id)
    if not row:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if row.status != "draft":
        raise HTTPException(status_code=409, detail=f"Only draft invoices can be deleted; this one is {row.status}. Void it instead.")
    log_audit_event(db, action="delete", entity_type="invoice", entity_id=str(row.id),
                    detail=f"Draft invoice {row.number} deleted")
    db.delete(row)
    db.commit()


def _payment_read(db: Session, payment: Payment) -> PaymentRead:
    from app.services.fx_settlement import realised_on
    out = PaymentRead.model_validate(payment)
    if payment.transaction_id:
        out.realised_fx, out.base_currency = realised_on(db, payment.transaction_id)
    return out


def _apply_payment(
    db: Session,
    inv: Invoice,
    *,
    amount: int,
    on: date,
    method: str,
    bank_code: str | None,
    reference: str | None,
    description: str | None,
) -> tuple[Payment, CreditNote | None]:
    """Post a payment against an invoice and update its open balance.

    Sales receipt: DR bank / CR trade debtors (and CR customer-credit for any
    overpayment). Bill payment: DR trade creditors / CR bank (and DR
    supplier-advance for overpayment). The excess is surfaced as a standalone
    entity credit — the invoice never goes to a negative balance.
    """
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Payment amount must be greater than zero.")
    assert_amount_places(inv.currency or default_currency(db, None), [amount])      # £7.505, half a rial
    _recognize_invoice(db, inv)
    db.flush()
    _paid, _credited, balance_due = _invoice_totals(db, inv)
    applied = min(amount, balance_due)
    excess = amount - applied
    bank = _resolve_bank_code(db, bank_code)

    if inv.kind == "sales":
        ar = resolve_account_code(db, "ar")
        lines: list[tuple[str, int, int, str | None]] = [(bank, amount, 0, bt(db, "inv_receipt", number=inv.number))]
        if applied > 0:
            lines.append((ar, 0, applied, bt(db, "inv_settle_ar", number=inv.number)))
        if excess > 0:
            lines.append((resolve_account_code(db, "customer_credit"), 0, excess, bt(db, "overpay_credit", number=inv.number)))
        direction, role = "in", "client"
    else:
        ap = resolve_account_code(db, "ap")
        lines = []
        if applied > 0:
            lines.append((ap, applied, 0, bt(db, "bill_settle_ap", number=inv.number)))
        if excess > 0:
            lines.append((resolve_account_code(db, "supplier_advance"), excess, 0, bt(db, "overpay_advance", number=inv.number)))
        lines.append((bank, 0, amount, bt(db, "bill_payment", number=inv.number)))
        direction, role = "out", "supplier"

    txn = _post_entry(
        db, on=on, reference=(reference or inv.number),
        description=(description or bt(db, "inv_payment" if inv.kind == "sales" else "bill_payment_desc", number=inv.number)),
        currency=inv.currency, lines=lines,
        entity_links=[(inv.entity_id, role)] if inv.entity_id else [],
        audit_detail=f"Payment {amount} {inv.currency} on invoice {inv.number}",
    )
    payment = Payment(
        invoice_id=inv.id, date=on, amount=plain(amount), currency=inv.currency,
        method=(method or "bank"), direction=direction, transaction_id=txn.id,
    )
    db.add(payment)
    credit: CreditNote | None = None
    if excess > 0:
        credit = CreditNote(
            invoice_id=inv.id, entity_id=inv.entity_id, kind=inv.kind, date=on,
            amount=plain(excess), currency=inv.currency,
            reason=f"Overpayment on invoice {inv.number}", note_type="credit",
            transaction_id=txn.id,
        )
        db.add(credit)
    db.flush()
    # foreign invoice: the receivable/payable at the invoice's rate, the
    # difference as realised FX (roadmap §4.6)
    from app.services.fx_settlement import settle
    settle(db, txn, inv)
    paid2, credited2, balance2 = _invoice_totals(db, inv)
    _recompute_status(inv, paid2, credited2, balance2)
    return payment, credit


@router.post("/{invoice_id}/payments", response_model=PaymentRead, status_code=201)
def add_payment(invoice_id: UUID, payload: PaymentCreate, db: Session = Depends(get_db)) -> PaymentRead:
    inv = db.get(Invoice, invoice_id, with_for_update=True)      # one money movement on an invoice at a time
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status in ("canceled", "voided"):
        raise HTTPException(status_code=409, detail=f"Cannot pay a {inv.status} invoice.")
    if payload.currency and payload.currency.strip().upper() != (inv.currency or "").upper():
        raise HTTPException(status_code=400, detail=f"Payment currency must match the invoice ({inv.currency}).")
    try:
        payment, _credit = _apply_payment(
            db, inv,
            amount=plain(payload.amount),
            on=payload.date or date.today(),
            method=payload.method,
            bank_code=payload.bank_account_code,
            reference=payload.reference,
            description=payload.description,
        )
    except AccountResolutionError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=f"Could not post the payment — {e}") from e
    db.commit()
    db.refresh(payment)
    return _payment_read(db, payment)


@router.get("/{invoice_id}/payments", response_model=list[PaymentRead])
def list_payments(invoice_id: UUID, db: Session = Depends(get_db)) -> list[PaymentRead]:
    if not db.get(Invoice, invoice_id):
        raise HTTPException(status_code=404, detail="Invoice not found")
    rows = db.execute(
        select(Payment).where(Payment.invoice_id == invoice_id).order_by(Payment.date, Payment.created_at)
    ).scalars().all()
    return [_payment_read(db, r) for r in rows]


def _vat_share(inv: Invoice, gross):
    """The VAT inside ``gross`` of this invoice, in its own proportion (the VAT
    return and TTMS split a credit note the same way)."""
    _subtotal, tax_total, grand_total = _tax_breakdown(inv)
    if tax_total <= 0 or grand_total <= 0:
        return 0
    # to the invoice currency's places, half-up (pence for pounds; whole rials half-up, issue #2)
    return quantize(to_decimal(tax_total) * to_decimal(gross) / to_decimal(grand_total), inv.currency)


def _credited_vat(db: Session, inv: Invoice, credited, amount):
    """The VAT inside a credit of ``amount`` on top of ``credited`` already:
    the invoice's VAT share of everything credited so far, less what its
    earlier notes reversed. Rounding never piles up, so notes that credit an
    invoice in full reverse exactly its VAT (367 + 367 + 366 of 1,100 reverse
    33 + 34 + 33 of 100, issue #39). Fixed here, once: the VAT returns read
    it back from the note's entry (app/services/credit_note_vat)."""
    from app.services.credit_note_vat import posted_vats
    earlier = db.execute(select(CreditNote).where(
        CreditNote.invoice_id == inv.id, CreditNote.note_type == "reduction")).scalars().all()
    posted = posted_vats(db, earlier)
    already = sum((to_decimal(posted[cn.id]) if cn.id in posted else to_decimal(_vat_share(inv, cn.amount or 0))
                   for cn in earlier), Decimal(0))
    vat = to_decimal(_vat_share(inv, credited + amount)) - already
    return plain(min(max(vat, Decimal(0)), to_decimal(amount)))


def _assert_rate_on(db: Session, currency: str | None, on: date) -> None:
    """Stock is kept in the base currency: goods back on a foreign bill need the day's rate."""
    from app.services.fx_base import base_currency, rate_to_base
    ccy = (currency or "").upper()
    if ccy and ccy != base_currency(db).upper() and not rate_to_base(db, ccy, on):
        raise HTTPException(status_code=422, detail=(
            f"Add the exchange rate for {ccy} on {on.isoformat()} first: stock is kept in the base currency."))


@router.get("/{invoice_id}/stock-returns")
def stock_returns(invoice_id: UUID, db: Session = Depends(get_db)) -> dict:
    """What of an invoice's stock can come back on a credit note, line by item:
    what it moved, what came back, what is left, and the price each unit was
    invoiced at, without and with its tax (the credit note form suggests its
    amount from these). ``enabled`` is whether stock posts at all."""
    from app.models.inventory import InventoryItem
    from app.services import inventory_ledger
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    enabled = inventory_ledger.start_date(db) is not None
    rows = []
    for item_id, q in (inventory_ledger.returnable(db, inv) if enabled else {}).items():
        item = db.get(InventoryItem, item_id)
        lines = [it for it in (inv.items or []) if it.inventory_item_id == item_id]
        n = sum((to_decimal(it.quantity or 0) for it in lines), Decimal(0))
        net = sum((to_decimal(it.line_total or 0) for it in lines), Decimal(0))
        old = tax_service.half_even_vat(inv)
        tax = sum((to_decimal(_line_tax(it.line_total, it.tax_rate, it.taxable, inv.currency, old)) for it in lines),
                  Decimal(0))
        q6 = Decimal("0.000001")
        rows.append({"item_id": str(item_id), "name": item.name if item else "", "unit": item.unit if item else "",
                     "moved": plain(q["moved"]), "back": plain(q["back"]), "left": plain(q["left"]),
                     "unit_price": plain((net / n).quantize(q6)) if n else 0,
                     "unit_gross": plain(((net + tax) / n).quantize(q6)) if n else 0})
    rows.sort(key=lambda r: r["name"].lower())
    return {"enabled": enabled, "number": inv.number, "kind": inv.kind, "currency": inv.currency, "lines": rows}


@router.post("/{invoice_id}/credit-notes", response_model=CreditNoteRead, status_code=201)
def add_credit_note(invoice_id: UUID, payload: CreditNoteCreate, db: Session = Depends(get_db)) -> CreditNoteRead:
    """A credit note against an invoice — paid or not (a return after payment
    is the common case). It reverses its share of the revenue or expense and
    of the VAT; first it settles what the invoice still owes, and any part
    beyond that becomes the party's credit (what we owe the customer, or the
    supplier owes us), to refund now (``refund``) or later, or to use on
    another invoice."""
    # locked: two credit notes at once could each pass the "left to credit" check
    inv = db.get(Invoice, invoice_id, with_for_update=True)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status in ("draft", "canceled", "voided"):
        raise HTTPException(status_code=409, detail=f"Cannot credit a {inv.status} invoice.")
    if payload.currency and payload.currency.strip().upper() != (inv.currency or "").upper():
        raise HTTPException(status_code=400, detail=f"Credit note currency must match the invoice ({inv.currency}).")
    amount = plain(payload.amount)
    assert_amount_places(inv.currency or default_currency(db, None), [amount])
    _recognize_invoice(db, inv)
    db.flush()
    _paid, credited, balance_due = _invoice_totals(db, inv)
    creditable = max(0, plain(inv.amount or 0) - credited)
    if amount > creditable:
        raise HTTPException(
            status_code=400,
            detail=f"Credit note ({amount}) exceeds what is left to credit ({creditable}).",
        )
    on = payload.date or date.today()
    # goods coming back with it, checked before anything posts (phase G3)
    from app.services import inventory_ledger
    returned = inventory_ledger.check_returns(db, inv, payload.returns, on)
    if returned and inv.kind == "purchase":
        _assert_rate_on(db, inv.currency, on)
    to_balance = min(amount, balance_due)
    excess = amount - to_balance
    vat = _credited_vat(db, inv, credited, amount)
    # Sales: DR sales returns (contra-revenue) + DR output VAT / CR trade
    # debtors (what was still owed) + CR customer credit (the rest).
    # Purchase: DR trade creditors + DR supplier advance / CR purchases + CR input VAT.
    try:
        if inv.kind == "sales":
            lines = [(resolve_account_code(db, "sales_returns"), amount - vat, 0, bt(db, "credit_note_sales", number=inv.number))]
            if vat:
                lines.append((resolve_account_code(db, "vat_output"), vat, 0, bt(db, "cn_vat_out", number=inv.number)))
            if to_balance:
                lines.append((resolve_account_code(db, "ar"), 0, to_balance, bt(db, "credit_note_ar", number=inv.number)))
            if excess:
                lines.append((resolve_account_code(db, "customer_credit"), 0, excess, bt(db, "cn_customer_credit", number=inv.number)))
            role = "client"
        else:
            lines = []
            if to_balance:
                lines.append((resolve_account_code(db, "ap"), to_balance, 0, bt(db, "credit_note_ap", number=inv.number)))
            if excess:
                lines.append((resolve_account_code(db, "supplier_advance"), excess, 0, bt(db, "cn_supplier_credit", number=inv.number)))
            # goods back to the supplier leave stock at what the bill paid for
            # them; the rest of the credit is off purchases (or, when the
            # supplier kept some of it, a cost)
            back = [(resolve_account_code(db, "inventory"), 0, round_amount(qty * price, inv.currency),
                     bt(db, "cn_stock_back", item=item.name, number=inv.number)) for item, qty, price in returned]
            back = [ln for ln in back if ln[2] > 0]
            lines.extend(back)
            rest = amount - vat - sum(ln[2] for ln in back)
            if rest > 0 or not back:
                lines.append((resolve_account_code(db, "expense"), 0, rest, bt(db, "credit_note_purchase", number=inv.number)))
            elif rest < 0:
                lines.append((resolve_account_code(db, "expense"), -rest, 0, bt(db, "cn_restocking", number=inv.number)))
            if vat:
                lines.append((resolve_account_code(db, "vat_input"), 0, vat, bt(db, "cn_vat_in", number=inv.number)))
            role = "supplier"
        txn = _post_entry(
            db, on=on, reference=inv.number,
            description=(payload.reason or bt(db, "credit_note", number=inv.number)),
            currency=inv.currency, lines=lines,
            entity_links=[(inv.entity_id, role)] if inv.entity_id else [],
            audit_detail=f"Credit note {amount} {inv.currency} against invoice {inv.number}",
        )
    except AccountResolutionError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=f"Could not post the credit note — {e}") from e
    note = CreditNote(
        invoice_id=inv.id, entity_id=inv.entity_id, kind=inv.kind, date=on,
        amount=amount, currency=inv.currency, reason=payload.reason,
        note_type="reduction", transaction_id=txn.id,
    )
    db.add(note)
    credit = None
    if excess:
        credit = CreditNote(
            invoice_id=inv.id, entity_id=inv.entity_id, kind=inv.kind, date=on,
            amount=excess, currency=inv.currency, reason=payload.reason,
            note_type="credit", transaction_id=txn.id,
        )
        db.add(credit)
    db.flush()
    if returned:
        inventory_ledger.record_returns(db, inv, note, returned, on=on, txn=txn)
        inventory_ledger.sync(db)
    from app.services.fx_settlement import settle
    settle(db, txn, inv)
    paid2, credited2, balance2 = _invoice_totals(db, inv)
    _recompute_status(inv, paid2, credited2, balance2)
    if credit is not None and payload.refund:
        _refund_credits(db, inv, [(credit, excess)], excess, on=on, bank_code=payload.bank_account_code)
    db.commit()
    db.refresh(note)
    return CreditNoteRead.model_validate(note)


def _refund_credits(db: Session, inv: Invoice, pairs: list, amount: int, *, on: date,
                    bank_code: str | None) -> Transaction:
    """Pay back ``amount`` of these credits (oldest first) in one entry. Sales:
    DR customer credit / CR bank. Purchase: DR bank / CR supplier advance."""
    bank = _resolve_bank_code(db, bank_code)
    if inv.kind == "sales":
        lines = [(resolve_account_code(db, "customer_credit"), amount, 0, bt(db, "credit_refund_credit", number=inv.number)),
                 (bank, 0, amount, bt(db, "credit_refund_bank_out", number=inv.number))]
        role = "client"
    else:
        lines = [(bank, amount, 0, bt(db, "credit_refund_bank_in", number=inv.number)),
                 (resolve_account_code(db, "supplier_advance"), 0, amount, bt(db, "credit_refund_advance", number=inv.number))]
        role = "supplier"
    txn = _post_entry(
        db, on=on, reference=inv.number, description=bt(db, "credit_refund", number=inv.number),
        currency=inv.currency, lines=lines,
        entity_links=[(inv.entity_id, role)] if inv.entity_id else [],
        audit_detail=f"Refund {amount} {inv.currency} of the credit on invoice {inv.number}",
    )
    left = amount
    for credit, avail in pairs:
        take = min(left, avail)
        if take <= 0:
            break
        db.add(CreditNote(
            invoice_id=credit.invoice_id, entity_id=credit.entity_id, kind=credit.kind, date=on,
            amount=take, currency=credit.currency, note_type="refund", credit_id=credit.id,
            transaction_id=txn.id,
        ))
        left -= take
    db.flush()
    return txn


@router.post("/{invoice_id}/refund-credit", response_model=InvoiceRead)
def refund_credit(invoice_id: UUID, payload: CreditRefund, db: Session = Depends(get_db)) -> InvoiceRead:
    """Pay back the credit this invoice gave rise to (a credit note beyond what
    it owed, or an overpayment): all of what is left, or ``amount`` of it."""
    from app.services import credits
    inv = db.get(Invoice, invoice_id, with_for_update=True)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    # locked: two refunds at once paid the same credit out twice (security review, 2026-10-06)
    pairs = credits.for_invoice(db, inv.id, lock=True)
    available = credits.total(pairs)
    if available <= 0:
        raise HTTPException(status_code=409, detail="There is no credit to refund on this invoice.")
    amount = plain(payload.amount or available)
    if amount > available:
        raise HTTPException(status_code=400, detail=f"Refund ({amount}) exceeds the credit left ({available}).")
    try:
        _refund_credits(db, inv, pairs, amount, on=payload.date or date.today(), bank_code=payload.bank_account_code)
    except AccountResolutionError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=f"Could not post the refund — {e}") from e
    db.commit()
    db.refresh(inv)
    return _to_read(inv)


@router.post("/{invoice_id}/apply-credit", response_model=PaymentRead, status_code=201)
def apply_credit(invoice_id: UUID, payload: CreditApply, db: Session = Depends(get_db)) -> PaymentRead:
    """Settle this invoice from the party's available credit (oldest first): a
    customer's credit pays a sales invoice, a supplier's credit a bill. Posts
    DR customer credit / CR trade debtors (or DR trade creditors / CR supplier
    advance) — no money moves — and records it as a payment by credit."""
    from app.services import credits
    inv = db.get(Invoice, invoice_id, with_for_update=True)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status in ("draft", "canceled", "voided"):
        raise HTTPException(status_code=409, detail=f"Cannot pay a {inv.status} invoice.")
    _recognize_invoice(db, inv)
    db.flush()
    _paid, _credited, balance_due = _invoice_totals(db, inv)
    if balance_due <= 0:
        raise HTTPException(status_code=409, detail="Nothing is still owed on this invoice.")
    pairs = credits.for_party(db, inv.entity_id, inv.kind, inv.currency, lock=True)
    available = credits.total(pairs)
    if available <= 0:
        raise HTTPException(status_code=409, detail="There is no credit to use for this invoice.")
    amount = min(plain(payload.amount or available), available, balance_due)
    on = payload.date or date.today()
    try:
        if inv.kind == "sales":
            lines = [(resolve_account_code(db, "customer_credit"), amount, 0, bt(db, "credit_applied_credit", number=inv.number)),
                     (resolve_account_code(db, "ar"), 0, amount, bt(db, "credit_applied_ar", number=inv.number))]
            direction, role = "in", "client"
        else:
            lines = [(resolve_account_code(db, "ap"), amount, 0, bt(db, "credit_applied_ap", number=inv.number)),
                     (resolve_account_code(db, "supplier_advance"), 0, amount, bt(db, "credit_applied_advance", number=inv.number))]
            direction, role = "out", "supplier"
        txn = _post_entry(
            db, on=on, reference=inv.number, description=bt(db, "credit_applied", number=inv.number),
            currency=inv.currency, lines=lines,
            entity_links=[(inv.entity_id, role)] if inv.entity_id else [],
            audit_detail=f"Credit {amount} {inv.currency} applied to invoice {inv.number}",
        )
    except AccountResolutionError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=f"Could not post the payment — {e}") from e
    payment = Payment(invoice_id=inv.id, date=on, amount=amount, currency=inv.currency,
                      method="credit", direction=direction, transaction_id=txn.id)
    db.add(payment)
    left = amount
    for credit, avail in pairs:
        take = min(left, avail)
        if take <= 0:
            break
        db.add(CreditNote(
            invoice_id=inv.id, entity_id=credit.entity_id, kind=credit.kind, date=on, amount=take,
            currency=credit.currency, note_type="applied", credit_id=credit.id, transaction_id=txn.id,
        ))
        left -= take
    db.flush()
    paid2, credited2, balance2 = _invoice_totals(db, inv)
    _recompute_status(inv, paid2, credited2, balance2)
    db.commit()
    db.refresh(payment)
    return _payment_read(db, payment)


@router.get("/{invoice_id}/credit-notes", response_model=list[CreditNoteRead])
def list_credit_notes(invoice_id: UUID, db: Session = Depends(get_db)) -> list[CreditNoteRead]:
    if not db.get(Invoice, invoice_id):
        raise HTTPException(status_code=404, detail="Invoice not found")
    rows = db.execute(
        select(CreditNote).where(CreditNote.invoice_id == invoice_id).order_by(CreditNote.date, CreditNote.created_at)
    ).scalars().all()
    return [CreditNoteRead.model_validate(r) for r in rows]


def _reverse_txn(db: Session, transaction_id, *, reference: str, description: str) -> None:
    """Reverse a transaction via the shared ledger machinery (opposite-sign
    lines), skipping anything already reversed."""
    from app.services.ai_accountant.execute_service import _already_reversed
    from app.services.reporting.ledger_service import LedgerService

    if transaction_id is None:
        return
    if _already_reversed(db, str(transaction_id)):
        return
    LedgerService(db).reverse_journal_entry(
        transaction_id=transaction_id, reverse_date=date.today(),
        reference=reference, description=description, mark_undo=False,
    )
    # Mark the reversal in the audit trail so it isn't double-reversed.
    log_audit_event(
        db, action="undo", entity_type="transaction", entity_id=str(transaction_id),
        detail=description,
    )


def detach_payment(db: Session, inv: Invoice, payment: Payment) -> None:
    """Take a payment off an invoice so its balance reopens. The ledger side is
    the caller's: a reversal (chargeback) or a bounced cheque's own entry."""
    db.delete(payment)
    db.flush()
    if inv.status not in ("voided", "canceled"):
        # Drop the 'paid' latch first so _invoice_totals' legacy-paid override
        # doesn't mask the reopened balance; recompute from the real rows.
        inv.status = "issued"
        paid, credited, balance_due = _invoice_totals(db, inv)
        _recompute_status(inv, paid, credited, balance_due)


def _cheque_for_payment(db: Session, payment_id) -> "Commitment | None":
    from app.models.commitment import Commitment
    return db.execute(select(Commitment).where(Commitment.payment_id == payment_id)).scalars().first()


def _refuse_if_cheque(db: Session, payment: Payment) -> None:
    """A payment made by a cheque follows the cheque (roadmap §3.4): it comes
    off when the cheque bounces or is handed back, not by a reversal here."""
    if _cheque_for_payment(db, payment.id) is not None:
        raise HTTPException(status_code=409, detail=(
            "This payment is a cheque. Mark the cheque bounced or returned under Installments & cheques "
            "— that reopens the invoice and moves the cheque out of the books."))


@router.post("/{invoice_id}/void", response_model=InvoiceRead)
def void_invoice(invoice_id: UUID, db: Session = Depends(get_db)) -> InvoiceRead:
    """Void an invoice: reverse its recognition entry and every payment via
    the reversal machinery, set status 'voided', and keep the audit trail
    (rows are never hard-deleted)."""
    from app.services import credits
    inv = db.get(Invoice, invoice_id, with_for_update=True)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status == "voided":
        return _to_read(inv)
    # Its credit, refunded or used on another invoice, is money that really
    # moved: that is reversed first (security review, 2026-10-06).
    if credits.consumed(db, inv.id) > 0:
        raise HTTPException(status_code=409, detail=(
            "This invoice's credit was refunded or used on another invoice. Reverse those first, then void it."))

    # Reverse each payment first (reopen cash), then the recognition entry.
    payments = db.execute(select(Payment).where(Payment.invoice_id == inv.id)).scalars().all()
    if any(_cheque_for_payment(db, p.id) is not None for p in payments):
        raise HTTPException(status_code=409, detail=(
            "A cheque paid this invoice. Mark it bounced or returned under Installments & cheques first."))
    # A void unwinds the invoice, its payments and its credit notes: none of
    # them may sit in a closed period, as create, pay and credit refuse (#184).
    from app.services.period_service import assert_period_open
    note_dates = db.execute(select(CreditNote.date).where(
        CreditNote.invoice_id == inv.id, CreditNote.note_type.in_(("reduction", "credit")))).scalars().all()
    for on in [inv.issue_date, *(p.date for p in payments), *note_dates]:
        assert_period_open(db, on)
    for p in payments:
        _reverse_txn(db, p.transaction_id, reference=f"VOID-PAY-{inv.number}",
                     description=bt(db, "void_payment", number=inv.number))
    # …and its credit notes: their returns, VAT and customer credit stayed on
    # the books after a void (security review, 2026-10-06)
    note_txns = dict.fromkeys(t for t in db.execute(select(CreditNote.transaction_id).where(
        CreditNote.invoice_id == inv.id, CreditNote.note_type.in_(("reduction", "credit")))).scalars() if t)
    for t in note_txns:
        _reverse_txn(db, t, reference=f"VOID-CN-{inv.number}", description=bt(db, "void_invoice", number=inv.number))
    _reverse_txn(db, inv.transaction_id, reference=f"VOID-{inv.number}",
                 description=bt(db, "void_invoice", number=inv.number))
    inv.status = "voided"
    # its stock moves back on the day, as its journal does (docs/PLAN_INVENTORY_GL.md)
    from app.services import inventory_ledger
    inventory_ledger.reverse_invoice(db, inv, on=date.today())
    inventory_ledger.sync(db)
    # Un-bill any time entries billed on this invoice so they can be re-invoiced
    # (atomic with the reversal) — never orphan or double-bill.
    from app.services.time_billing_service import unbill_for_invoice
    reverted = unbill_for_invoice(db, inv.id)
    # …and a bill made from a purchase order gives its quantities back (§4.8)
    from app.services.purchase_billing import unbill_for_invoice as unbill_po
    po_lines = unbill_po(db, inv.id)
    detail = f"Invoice {inv.number} voided"
    if reverted:
        detail += f"; {reverted} time entr{'y' if reverted == 1 else 'ies'} returned to unbilled"
    if po_lines:
        detail += f"; {po_lines} purchase-order line(s) back to unbilled"
    log_audit_event(db, action="update", entity_type="invoice", entity_id=str(inv.id),
                    detail=detail)
    db.commit()
    db.refresh(inv)
    return _to_read(inv)


@router.post("/{invoice_id}/payments/{payment_id}/reverse", response_model=InvoiceRead)
def reverse_payment(invoice_id: UUID, payment_id: UUID, db: Session = Depends(get_db)) -> InvoiceRead:
    """Reverse a single payment (chargeback / bounced payment): reverse its
    journal entry and remove it from the invoice so the open balance reopens.
    The reversal transaction stays in the ledger/audit trail."""
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    payment = db.get(Payment, payment_id)
    if not payment or payment.invoice_id != inv.id:
        raise HTTPException(status_code=404, detail="Payment not found on this invoice")
    _refuse_if_cheque(db, payment)
    _reverse_txn(db, payment.transaction_id, reference=f"CHGBK-{inv.number}",
                 description=bt(db, "reversed_payment", number=inv.number))
    detach_payment(db, inv, payment)
    log_audit_event(db, action="update", entity_type="invoice", entity_id=str(inv.id),
                    detail=f"Payment reversed on invoice {inv.number}")
    db.commit()
    db.refresh(inv)
    return _to_read(inv)


@router.get("/{invoice_id}/payments/{payment_id}/receipt")
def payment_receipt_pdf(invoice_id: UUID, payment_id: UUID, db: Session = Depends(get_db)) -> Response:
    """Branded receipt / payment confirmation for a payment recorded against an
    invoice. Tenant-scoped: a cross-company id 404s."""
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    payment = db.get(Payment, payment_id)
    if not payment or payment.invoice_id != inv.id:
        raise HTTPException(status_code=404, detail="Payment not found on this invoice")
    party = db.get(Entity, inv.entity_id) if inv.entity_id else None
    _, _, balance_due = _invoice_totals(db, inv)
    from app.services.documents import render_receipt_pdf
    pdf = render_receipt_pdf(db, payment, inv, party, balance_due)
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": content_disposition(f'receipt-{str(payment.id)[:8]}.pdf', inline=True)},
    )


@router.post("/{invoice_id}/mark-paid", response_model=InvoiceRead)
def mark_invoice_paid(
    invoice_id: UUID,
    payload: MarkInvoicePaidRequest,
    db: Session = Depends(get_db),
) -> InvoiceRead:
    """Thin wrapper over the payment path: settle the full open balance in one
    payment (kept for the existing UI button)."""
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    if inv.status in ("canceled", "voided"):
        raise HTTPException(status_code=409, detail=f"Cannot pay a {inv.status} invoice.")

    # Resolve a bank-entity override into a code, preserving prior behaviour.
    bank_code = (payload.bank_account_code or "").strip() or None
    if payload.bank_entity_id:
        bank_entity = db.get(Entity, payload.bank_entity_id)
        if not bank_entity or (bank_entity.type or "").strip().lower() != "bank":
            raise HTTPException(status_code=400, detail="Selected bank entity not found.")
        entity_code = (bank_entity.code or "").strip()
        if entity_code and db.execute(select(Account.id).where(Account.code == entity_code)).first():
            bank_code = entity_code

    try:
        _recognize_invoice(db, inv)
        db.flush()
        _paid, _credited, balance_due = _invoice_totals(db, inv)
        if balance_due > 0:
            _apply_payment(
                db, inv, amount=balance_due, on=payload.payment_date,
                method=payload.method, bank_code=bank_code,
                reference=payload.reference, description=payload.description,
            )
        else:
            _recompute_status(inv, _paid, _credited, balance_due)
    except AccountResolutionError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=f"Could not post the payment — {e}") from e
    db.commit()
    db.refresh(inv)
    return _to_read(inv)


@router.get("/{invoice_id}/timeline", response_model=list[InvoiceTimelineEvent])
def invoice_timeline(invoice_id: UUID, db: Session = Depends(get_db)) -> list[InvoiceTimelineEvent]:
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    # each event carries its values (params): the page says it in the reader's
    # language — the English ``detail`` reached a Persian user as it was
    events = [
        InvoiceTimelineEvent(at=inv.created_at, event="created", detail=f"Invoice {inv.number} created with status {inv.status}.",
                             params={"number": inv.number}),   # (its status then isn't kept: not the current one)
    ]
    from app.models.quote import Quote
    source = db.execute(select(Quote).where(Quote.converted_invoice_id == inv.id)).scalars().first()
    if source is not None:
        events.append(InvoiceTimelineEvent(
            at=source.created_at, event="quote",
            detail=f"Created from quote {source.number} (issued {source.issue_date.isoformat()}).",
            params={"number": source.number, "date": source.issue_date.isoformat()},
        ))
    if inv.transaction_id:
        txn = db.get(Transaction, inv.transaction_id)
        if txn:
            events.append(InvoiceTimelineEvent(at=txn.created_at, event="issued", detail=f"AR/AP recognised via transaction {txn.id}.",
                                               params={"kind": inv.kind}))
    for p in db.execute(select(Payment).where(Payment.invoice_id == invoice_id)).scalars().all():
        events.append(InvoiceTimelineEvent(
            at=p.created_at, event="payment",
            detail=f"{grouped(p.amount)} {p.currency} {'received' if p.direction == 'in' else 'paid'} ({p.method}).",
            params={"amount": plain(p.amount), "currency": p.currency, "direction": p.direction, "method": p.method},
        ))
    from app.models.invoice_email import InvoiceEmail
    for m in db.execute(select(InvoiceEmail).where(InvoiceEmail.invoice_id == invoice_id)).scalars().all():
        what = "Reminder" if m.kind == "reminder" else "Invoice"
        events.append(InvoiceTimelineEvent(
            at=m.created_at, event="email" if m.status == "sent" else "email_failed",
            detail=f"{what} e-mailed to {m.to_address}" + ("." if m.status == "sent" else f" — failed: {m.error}"),
            params={"kind": m.kind, "to": m.to_address, "error": m.error},
        ))
    notes = db.execute(select(CreditNote).where(CreditNote.invoice_id == invoice_id)).scalars().all()
    used_by = {}
    credit_ids = [n.id for n in notes if n.note_type == "credit"]
    if credit_ids:
        for child in db.execute(select(CreditNote).where(CreditNote.credit_id.in_(credit_ids),
                                                         CreditNote.note_type == "applied")).scalars().all():
            used_by.setdefault(child.credit_id, []).append(child)
    for n in notes:
        if n.note_type == "applied":
            continue                                   # its payment row says it on this invoice
        params = {"amount": plain(n.amount), "currency": n.currency, "reason": n.reason, "kind": n.kind}
        if n.note_type == "reduction":
            event, detail = "credit_note", f"Credit note {grouped(n.amount)} {n.currency}" + (f": {n.reason}" if n.reason else ".")
        elif n.note_type == "credit":
            event, detail = "credit", f"{grouped(n.amount)} {n.currency} credit to the {'customer' if n.kind == 'sales' else 'company'}."
        elif n.note_type == "withdrawn":
            event, detail = "credit_withdrawn", f"{grouped(n.amount)} {n.currency} of the credit taken back: the cheque that paid it bounced or was returned."
        else:
            event, detail = "refund", f"{grouped(n.amount)} {n.currency} of the credit refunded."
        events.append(InvoiceTimelineEvent(at=n.created_at, event=event, detail=detail, params=params))
        for child in used_by.get(n.id, []):
            target = db.get(Invoice, child.invoice_id) if child.invoice_id else None
            events.append(InvoiceTimelineEvent(
                at=child.created_at, event="credit_used",
                detail=f"{grouped(child.amount)} {child.currency} of the credit used on invoice {target.number if target else ''}.",
                params={"amount": plain(child.amount), "currency": child.currency, "number": target.number if target else ""},
            ))
    events.sort(key=lambda e: e.at)
    return events


@router.get("/{invoice_id}/pdf")
def invoice_pdf(
    invoice_id: UUID,
    lang: str | None = Query(None, pattern="^(en|ar|fa|bilingual)$"),
    db: Session = Depends(get_db),
) -> Response:
    inv = db.execute(select(Invoice).where(Invoice.id == invoice_id).options(selectinload(Invoice.items))).scalars().one_or_none()
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    from app.core.redaction import redacted_entity
    party = redacted_entity(db.get(Entity, inv.entity_id) if inv.entity_id else None)

    # Branded HTML→PDF engine (logo, brand colour, party cards, amount-in-words,
    # locale-aware RTL/LTR). Falls back to the legacy reportlab layout only if the
    # engine is unavailable in this environment.
    try:
        from app.services.documents import render_invoice_pdf
        pdf = render_invoice_pdf(db, inv, party, lang=lang)
        return Response(
            content=pdf, media_type="application/pdf",
            headers={"Content-Disposition": content_disposition(f'invoice-{inv.number}.pdf', inline=True)},
        )
    except Exception:  # pragma: no cover - defensive fallback
        import logging
        logging.getLogger(__name__).exception("branded invoice PDF failed; using legacy layout")

    amount = plain(inv.amount or 0)
    issue = inv.issue_date.isoformat() if inv.issue_date else "-"
    due = inv.due_date.isoformat() if inv.due_date else "-"
    status = (inv.status or "issued").upper()

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    page_w, page_h = A4
    margin = 16 * mm
    primary = colors.HexColor("#0f766e")
    ink = colors.HexColor("#0f172a")
    muted = colors.HexColor("#475569")
    soft = colors.HexColor("#e2e8f0")

    # Header band
    c.setFillColor(primary)
    c.roundRect(margin, page_h - 50 * mm, page_w - (2 * margin), 34 * mm, 7, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(margin + 8 * mm, page_h - 31 * mm, "INVOICE")
    c.setFont("Helvetica", 10)
    c.drawString(margin + 8 * mm, page_h - 37 * mm, "Accounting Assistant")

    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(page_w - margin - 8 * mm, page_h - 28 * mm, f"No. {inv.number}")
    c.setFont("Helvetica", 10)
    c.drawRightString(page_w - margin - 8 * mm, page_h - 34 * mm, f"Status: {status}")
    c.drawRightString(page_w - margin - 8 * mm, page_h - 40 * mm, f"Type: {(inv.kind or '').title()}")

    # Meta cards
    card_y = page_h - 90 * mm
    card_h = 30 * mm
    card_w = (page_w - (2 * margin) - 8 * mm) / 2
    c.setFillColor(colors.white)
    c.setStrokeColor(soft)
    c.roundRect(margin, card_y, card_w, card_h, 6, fill=1, stroke=1)
    c.roundRect(margin + card_w + 8 * mm, card_y, card_w, card_h, 6, fill=1, stroke=1)

    c.setFillColor(muted)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(margin + 5 * mm, card_y + card_h - 8 * mm, "Bill To")
    c.setFillColor(ink)
    c.setFont("Helvetica", 11)
    c.drawString(margin + 5 * mm, card_y + card_h - 15 * mm, (party.name if party else "Unspecified party")[:60])
    c.setFont("Helvetica", 9)
    c.setFillColor(muted)
    c.drawString(margin + 5 * mm, card_y + card_h - 21 * mm, f"Entity type: {(party.type if party else '-')}")

    rx = margin + card_w + 8 * mm
    c.setFillColor(muted)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(rx + 5 * mm, card_y + card_h - 8 * mm, "Invoice Dates")
    c.setFillColor(ink)
    c.setFont("Helvetica", 10)
    c.drawString(rx + 5 * mm, card_y + card_h - 15 * mm, f"Issue: {issue}")
    c.drawString(rx + 5 * mm, card_y + card_h - 21 * mm, f"Due: {due}")

    item_rows = list(inv.items or [])
    if not item_rows:
        item_rows = [
            InvoiceItem(
                invoice_id=inv.id,
                product_name=(inv.description or "Service / Product"),
                quantity=1,
                unit_price=amount,
                line_total=amount,
            )
        ]
    visible_rows = item_rows[:8]

    # Line item table
    table_y = card_y - 62 * mm
    row_h = 8 * mm
    table_h = (10 * mm) + (len(visible_rows) * row_h) + (4 * mm)
    c.setStrokeColor(soft)
    c.roundRect(margin, table_y, page_w - (2 * margin), table_h, 6, fill=0, stroke=1)
    c.setFillColor(colors.HexColor("#f8fafc"))
    c.roundRect(margin, table_y + table_h - 10 * mm, page_w - (2 * margin), 10 * mm, 6, fill=1, stroke=0)
    table_left = margin + 5 * mm
    table_right = page_w - margin - 5 * mm
    qty_left = margin + 100 * mm
    qty_right = margin + 120 * mm
    unit_right = margin + 154 * mm
    # Keep a clear gutter between Unit Price and Line Total to avoid overlap with large amounts.
    line_total_right = table_right
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(table_left, table_y + table_h - 6.8 * mm, "Description")
    c.drawString(qty_left, table_y + table_h - 6.8 * mm, "Qty")
    c.drawRightString(unit_right, table_y + table_h - 6.8 * mm, "Unit Price")
    c.drawRightString(line_total_right, table_y + table_h - 6.8 * mm, "Line Total")

    c.setFont("Helvetica", 9.5)
    c.setFillColor(ink)
    y = table_y + table_h - 15 * mm
    for row in visible_rows:
        qty_text = f"{float(row.quantity):.2f}".rstrip("0").rstrip(".")
        c.drawString(table_left, y, (row.product_name or "Item")[:68])
        c.drawRightString(qty_right, y, qty_text or "1")
        c.drawRightString(unit_right, y, fmt_amount(row.unit_price or 0, inv.currency))
        c.drawRightString(line_total_right, y, f"{fmt_amount(row.line_total or 0, inv.currency)} {inv.currency}")
        y -= row_h
    if len(item_rows) > len(visible_rows):
        c.setFont("Helvetica-Oblique", 8.5)
        c.setFillColor(muted)
        c.drawString(table_left, table_y + 2.5 * mm, f"+ {len(item_rows) - len(visible_rows)} more lines")

    # Total box
    total_y = table_y - 22 * mm
    total_w = 64 * mm
    total_x = page_w - margin - total_w
    c.setFillColor(colors.HexColor("#f0fdfa"))
    c.setStrokeColor(soft)
    c.roundRect(total_x, total_y, total_w, 18 * mm, 6, fill=1, stroke=1)
    c.setFillColor(muted)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(total_x + 5 * mm, total_y + 12 * mm, "TOTAL DUE")
    c.setFillColor(primary)
    c.setFont("Helvetica-Bold", 14)
    c.drawRightString(total_x + total_w - 5 * mm, total_y + 5.5 * mm, f"{grouped(amount)} {inv.currency}")

    # Footer
    c.setFillColor(muted)
    c.setFont("Helvetica", 8.5)
    c.drawString(margin, 15 * mm, "Generated by Accounting Assistant")
    c.drawRightString(page_w - margin, 15 * mm, f"Invoice ID: {inv.id}")
    c.showPage()
    c.save()
    headers = {"Content-Disposition": content_disposition(f'invoice-{inv.number}.pdf', inline=True)}
    return Response(content=buf.getvalue(), media_type="application/pdf", headers=headers)
