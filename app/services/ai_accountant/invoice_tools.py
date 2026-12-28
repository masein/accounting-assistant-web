"""Invoice tools for the AI accountant (roadmap 2026-09 §5.1 — no tool
touched invoices before, so "which invoices are overdue?" and "record Acme's
payment of invoice 1042" were invisible to the assistant).

Read: list_invoices, get_invoice, get_party_balances (who owes whom, by the books). Proposals (confirm-gated, executed in
invoice_execute.py through the same invoice code the UI uses):
propose_record_invoice_payment, propose_create_invoice.
"""
from __future__ import annotations

import uuid
from datetime import date as _date
from typing import Any

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.models.entity import Entity
from app.models.invoice import Invoice

from .base import BaseTool, ToolContext, ToolError, Replaceable
from .time_tools import _find_entity, _register
from app.services.locale_service import book_today
from app.core.money import Money, plain, round_amount, to_decimal, grouped


def _totals(ctx: ToolContext, inv: Invoice) -> tuple[int, int, int, int]:
    from app.api.invoices import _invoice_totals, _overpayment
    paid, credited, balance = _invoice_totals(ctx.db, inv)
    return paid, credited, balance, _overpayment(ctx.db, inv)


def _read(ctx: ToolContext, inv: Invoice, today: _date) -> dict[str, Any]:
    paid, credited, balance, overpaid = _totals(ctx, inv)
    ent = ctx.db.get(Entity, inv.entity_id) if inv.entity_id else None
    return {
        "id": str(inv.id), "number": inv.number, "kind": inv.kind, "status": inv.status,
        "party": ent.name if ent else None, "issue_date": inv.issue_date.isoformat(),
        "due_date": inv.due_date.isoformat(), "amount": plain(inv.amount or 0), "currency": inv.currency,
        "amount_paid": paid, "credited": credited, "balance_due": balance, "overpaid": overpaid,
        "overdue_days": max(0, (today - inv.due_date).days) if balance > 0 and inv.status not in ("draft", "voided", "canceled") else 0,
    }


def find_invoice(ctx: ToolContext, ref: str) -> Invoice:
    """Resolve an invoice by id or number (exact, then contains)."""
    ref = (ref or "").strip()
    if not ref:
        raise ToolError("invoice reference is empty", code="invoice_not_found")
    try:
        row = ctx.db.get(Invoice, uuid.UUID(ref))
        if row:
            return row
    except ValueError:
        pass
    rows = ctx.db.execute(select(Invoice).where(Invoice.number.ilike(ref))).scalars().all()
    if not rows:
        rows = ctx.db.execute(select(Invoice).where(Invoice.number.ilike(f"%{ref}%"))).scalars().all()
    if not rows:
        raise ToolError(f"No invoice matches {ref!r}", code="invoice_not_found")
    if len(rows) > 1:
        raise ToolError(f"{len(rows)} invoices match {ref!r}: " + ", ".join(r.number for r in rows[:6]) + " — ask which one.",
                        code="invoice_ambiguous")
    return rows[0]


# ---------------------------------------------------------------------------
# READ
# ---------------------------------------------------------------------------

class ListInvoicesInput(BaseModel):
    kind: str | None = Field(None, description="sales (what customers owe us) or purchase (what we owe suppliers). Omit for both.")
    open_only: bool = Field(True, description="Only invoices with a balance still due (default). False lists paid/voided too.")
    overdue_only: bool = Field(False, description="Only invoices past their due date with a balance.")
    party: str | None = Field(None, description="Customer/supplier name to filter by.")
    from_date: _date | None = Field(None, description="Only invoices issued on or after this day.")
    to_date: _date | None = Field(None, description="Only invoices issued on or before this day.")
    issued_only: bool = Field(False, description="Leave out draft, voided and canceled invoices; with open_only false: issued ones, paid or not.")
    limit: int = Field(25, ge=1, le=200)


class ListInvoices(BaseTool):
    name = "list_invoices"
    category = "read"
    description = (
        "Invoices with their balances: open, overdue (days late), paid, per customer or supplier. "
        "Use for 'which invoices are overdue?', 'what does Acme owe us?', 'how much do we owe suppliers?', "
        "'show invoice 1042'. Amounts are in each invoice's currency; totals are per currency, never mixed. Pure read."
    )
    InputSchema = ListInvoicesInput

    async def run(self, ctx: ToolContext, args: ListInvoicesInput) -> dict[str, Any]:
        today = _date.today()
        q = select(Invoice)
        if args.kind:
            q = q.where(Invoice.kind == args.kind.strip().lower())
        if args.party:
            ent = _find_entity(ctx, args.party, ("client", "supplier", "customer"))
            if ent is None:
                raise ToolError(f"No customer or supplier named {args.party!r}", code="entity_not_found")
            q = q.where(Invoice.entity_id == ent.id)
        if args.from_date:
            q = q.where(Invoice.issue_date >= args.from_date)
        if args.to_date:
            q = q.where(Invoice.issue_date <= args.to_date)
        rows = ctx.db.execute(q.order_by(Invoice.due_date)).scalars().all()
        out = []
        for inv in rows:
            r = _read(ctx, inv, today)
            if args.open_only and (r["balance_due"] <= 0 or inv.status in ("draft", "voided", "canceled")):
                continue
            if args.issued_only and inv.status in ("draft", "voided", "canceled"):
                continue
            if args.overdue_only and r["overdue_days"] <= 0:
                continue
            out.append(r)
        totals: dict[str, dict[str, int]] = {}
        for r in out:
            t = totals.setdefault(r["currency"], {"balance_due": 0, "count": 0, "overdue_balance": 0})
            t["balance_due"] += r["balance_due"]; t["count"] += 1
            if r["overdue_days"]:
                t["overdue_balance"] += r["balance_due"]
        return {"invoices": out[: args.limit], "count": len(out), "totals_by_currency": totals, "today": today.isoformat()}


class GetInvoiceInput(BaseModel):
    invoice: str = Field(..., description="Invoice number or id.")


class GetInvoice(BaseTool):
    name = "get_invoice"
    category = "read"
    description = "One invoice in full: party, dates, amount, payments so far, balance due, over-payment credit. Pure read."
    InputSchema = GetInvoiceInput

    async def run(self, ctx: ToolContext, args: GetInvoiceInput) -> dict[str, Any]:
        from app.models.payment import Payment
        inv = find_invoice(ctx, args.invoice)
        r = _read(ctx, inv, _date.today())
        pays = ctx.db.execute(select(Payment).where(Payment.invoice_id == inv.id).order_by(Payment.date)).scalars().all()
        r["payments"] = [{"id": str(p.id), "date": p.date.isoformat(), "amount": plain(p.amount or 0),
                          "method": getattr(p, "method", None), "reference": getattr(p, "reference", None)} for p in pays]
        return r


# ---------------------------------------------------------------------------
# PROPOSALS
# ---------------------------------------------------------------------------

class ProposeRecordInvoicePaymentInput(Replaceable):
    invoice: str = Field(..., description="Invoice number or id being paid.")
    amount: Money = Field(..., gt=0, description="In the invoice's currency, pence included: £600.50 is 600.50 (never ×100).")
    date: _date | None = Field(None, description="Payment date (defaults to today).")
    method: str = Field("bank", description="bank | cash | transfer")
    bank_account_code: str | None = Field(None, description="Cash/bank account code the money moved through (optional; the default bank is used).")
    reference: str | None = None
    bank_statement_row_id: str | None = Field(
        None, description="When the payment is a bank statement row (review_bank_statement), the row's row_id: "
                          "on confirm the row is marked as posted so it is never offered again.")
    description: str | None = Field(None, description="What the card shows as its title (a statement row's text).")


class ProposeRecordInvoicePayment(BaseTool):
    name = "propose_record_invoice_payment"
    category = "proposal"
    description = (
        "Record a payment against an EXISTING invoice — a customer paying our sales invoice or us paying a "
        "supplier's purchase invoice. Use this (not propose_create_transaction) whenever the user names an "
        "invoice; it clears the receivable/payable and books any excess as customer credit / supplier advance. "
        "Returns a confirm card; nothing is posted until the user confirms."
    )
    InputSchema = ProposeRecordInvoicePaymentInput

    async def run(self, ctx: ToolContext, args: ProposeRecordInvoicePaymentInput) -> dict[str, Any]:
        inv = find_invoice(ctx, args.invoice)
        if inv.status in ("voided", "canceled", "draft"):
            raise ToolError(f"Invoice {inv.number} is {inv.status}; it cannot take a payment.", code="invoice_not_payable")
        _paid, _cred, balance, _over = _totals(ctx, inv)
        when = args.date or book_today(ctx.db)
        excess = max(0, args.amount - balance)
        payload = {"invoice_id": str(inv.id), "invoice_number": inv.number, "amount": args.amount,
                   "date": when.isoformat(), "method": args.method, "bank_account_code": args.bank_account_code,
                   "reference": args.reference, "currency": inv.currency,
                   "lines": _payment_lines(ctx, inv, args.amount, balance, args.bank_account_code)}
        if args.bank_statement_row_id:
            payload["bank_statement_row_id"] = args.bank_statement_row_id
        if args.description:
            payload["description"] = args.description[:1024]
        token = _register(ctx, self.name, payload)
        direction = "received from" if inv.kind == "sales" else "paid to"
        ent = ctx.db.get(Entity, inv.entity_id) if inv.entity_id else None
        summary = (f"Payment of {grouped(args.amount)} {inv.currency} {direction} {ent.name if ent else 'the party'} "
                   f"for invoice {inv.number} on {when.isoformat()} ({args.method}). Balance before: {grouped(balance)}; after: {grouped(max(0, balance - args.amount))}.")
        if excess:
            summary += f" The {grouped(excess)} above the balance is booked as {'customer credit' if inv.kind == 'sales' else 'a supplier advance'}."
        return {"confirmation_token": str(token), "status": "pending", "summary": summary, "tool_name": self.name,
                "preview": {**payload, "balance_before": balance, "balance_after": max(0, balance - args.amount), "excess_to_credit": excess}}


def _payment_lines(ctx: ToolContext, inv: Invoice, amount: int, balance: int, bank_code: str | None) -> list[dict]:
    """The entry the payment will post (app.api.invoices._apply_payment), for
    the card: the bank, the receivable or payable it clears, any excess."""
    from app.api.invoices import _resolve_bank_code
    from app.services.account_resolver import resolve_account_code
    try:
        bank = _resolve_bank_code(ctx.db, bank_code)
        applied, excess = min(amount, balance), max(0, amount - balance)
        if inv.kind == "sales":
            out = [{"account_code": bank, "debit": amount, "credit": 0}]
            if applied:
                out.append({"account_code": resolve_account_code(ctx.db, "ar"), "debit": 0, "credit": applied})
            if excess:
                out.append({"account_code": resolve_account_code(ctx.db, "customer_credit"), "debit": 0, "credit": excess})
            return out
        out = []
        if applied:
            out.append({"account_code": resolve_account_code(ctx.db, "ap"), "debit": applied, "credit": 0})
        if excess:
            out.append({"account_code": resolve_account_code(ctx.db, "supplier_advance"), "debit": excess, "credit": 0})
        return out + [{"account_code": bank, "debit": 0, "credit": amount}]
    except Exception:  # noqa: BLE001 — the card just shows no lines; posting resolves them itself
        return []


class InvoiceLineIn(BaseModel):
    description: str = Field(..., min_length=1)
    quantity: float = Field(1, gt=0)
    unit_price: Money = Field(..., ge=0, description="Pence included: £19.99 is 19.99 (never ×100).")
    tax_rate: float | None = Field(None, ge=0, le=100, description="VAT percent; omit for the country's standard rate.")

    @field_validator("description", mode="before")
    @classmethod
    def _description(cls, v):
        # stripped before min_length, so a line of only spaces is refused here
        # rather than when the user approves the card (#168)
        return v.strip() if isinstance(v, str) else v


class ProposeCreateInvoiceInput(Replaceable):
    kind: str = Field("sales", description="sales (we bill a customer) or purchase (a supplier bills us).")
    party: str = Field(..., description="Customer (sales) or supplier (purchase) name — must already exist.")
    lines: list[InvoiceLineIn] = Field(..., min_length=1)
    issue_date: _date | None = None
    due_date: _date | None = Field(None, description="Defaults to issue date + 30 days.")
    currency: str | None = None
    number: str | None = Field(None, description="Invoice number; generated when omitted.")
    description: str | None = None


class ProposeCreateInvoice(BaseTool):
    name = "propose_create_invoice"
    category = "proposal"
    description = (
        "Draft a sales or purchase invoice with line items for an existing customer/supplier and issue it "
        "(the receivable/payable is recognised on confirm). Use for 'invoice Acme 3 million for consulting', "
        "'record the supplier's bill of 500 for paper'. Returns a confirm card."
    )
    InputSchema = ProposeCreateInvoiceInput

    async def run(self, ctx: ToolContext, args: ProposeCreateInvoiceInput) -> dict[str, Any]:
        kind = args.kind.strip().lower()
        if kind not in ("sales", "purchase"):
            raise ToolError("kind must be sales or purchase", code="bad_kind")
        ent = _find_entity(ctx, args.party, ("client", "customer") if kind == "sales" else ("supplier",))
        if ent is None:
            raise ToolError(f"No {'customer' if kind == 'sales' else 'supplier'} named {args.party!r} — create the party first.", code="entity_not_found")
        from datetime import timedelta
        from app.services.fx_service import get_reporting_currency
        issue = args.issue_date or book_today(ctx.db)
        due = args.due_date or issue + timedelta(days=30)
        currency = (args.currency or get_reporting_currency(ctx.db) or "IRR").upper()
        number = (args.number or f"{'INV' if kind == 'sales' else 'BILL'}-{issue.strftime('%Y%m%d')}-{uuid.uuid4().hex[:4].upper()}").strip()
        lines = [l.model_dump() for l in args.lines]
        # a line with no rate is standard-rated, as the invoice will bill it, not 0% (#122)
        from app.services.tax_rate_service import standard_vat_code, tax_rate_for
        std_code = standard_vat_code(ctx.db)
        std = tax_rate_for(ctx.db, std_code, issue) if std_code else None
        for l in lines:
            if l["tax_rate"] is None and std is not None:
                # the code too, so the posted line carries it as a form-made one does
                l["tax_rate"], l["tax_code"] = float(std), std_code
        # as the invoice will: each line to the currency's places, then its VAT (app.api.invoices)
        from app.api.invoices import _line_tax
        totals = [round_amount(to_decimal(repr(float(l["quantity"]))) * to_decimal(l["unit_price"]), currency) for l in lines]
        subtotal = sum(totals)
        tax = sum(_line_tax(t, l["tax_rate"] or 0, True, currency) for t, l in zip(totals, lines))
        if (currency or "").upper() == "IRR":
            from .proposal_tools import _guard_toman
            _guard_toman(ctx, subtotal)       # «۵۰ میلیون تومان» is 500,000,000 rials
        payload = {"kind": kind, "entity_id": str(ent.id), "party": ent.name, "number": number,
                   "issue_date": issue.isoformat(), "due_date": due.isoformat(), "currency": currency,
                   "lines": lines, "description": args.description}
        token = _register(ctx, self.name, payload)
        summary = (f"{'Sales invoice' if kind == 'sales' else 'Purchase invoice'} {number} for {ent.name}: "
                   f"{grouped(subtotal)} {currency}" + (f" + tax {grouped(tax)}" if tax else "") + f", issued {issue.isoformat()}, due {due.isoformat()}; "
                   + "; ".join(f"{l['description']} × {l['quantity']:g} @ {grouped(l['unit_price'])}" for l in lines))
        return {"confirmation_token": str(token), "status": "pending", "summary": summary,
                "preview": {**payload, "subtotal": subtotal, "tax": tax, "total": subtotal + tax}}


class GetPartyBalancesInput(BaseModel):
    side: str = Field("both", description="debtors (who owes us), creditors (whom we owe) or both.")
    party: str | None = Field(None, description="One party's name (customer, supplier, employee, partner) to filter by.")
    limit: int = Field(10, ge=1, le=100)


class GetPartyBalances(BaseTool):
    name = "get_party_balances"
    category = "read"
    description = (
        "Who owes us and whom we owe, by the books: each party's balance from the ledger "
        "(receivables, payables, customer advances, salaries owed, partners' current accounts), "
        "the debtors and creditors report. Use for 'who owes us?', 'whom do we owe?', «کی به ما بدهکاره؟», "
        "«به کی بدهکاریم؟», 'what is X's balance?'. Open invoices are list_invoices; a migrated or "
        "hand-kept company has balances but few or no invoices. Amounts in the base currency. Pure read."
    )
    InputSchema = GetPartyBalancesInput

    async def run(self, ctx: ToolContext, args: GetPartyBalancesInput) -> dict[str, Any]:
        from app.services.fx_base import base_currency
        from app.services.reporting.operations_report_service import OperationsReportService
        cur = base_currency(ctx.db)
        rep = OperationsReportService(ctx.db).debtor_creditor(_date(1900, 1, 1), _date.today(), currency=cur)
        side = (args.side or "both").strip().lower()
        want = {"debtors", "creditors"} if side not in ("debtors", "creditors") else {side}
        needle = None
        if args.party:
            from app.utils.text import fold_fa
            needle = fold_fa(args.party.strip()).lower()
            try:                                   # the model passed find_entity's id (AI QA, 2026-10-12)
                ent = ctx.db.get(Entity, uuid.UUID(args.party.strip()))
                if ent is not None:
                    needle = fold_fa(ent.name).lower()
            except ValueError:
                pass
        out: dict[str, Any] = {"as_of": _date.today().isoformat(), "currency": cur}
        for name in ("debtors", "creditors"):
            if name not in want:
                continue
            rows = [{"party": r.entity_name, "type": r.entity_type, "balance": plain(r.total),
                     "over_90_days": plain(r.days_90_plus)} for r in getattr(rep, name)]
            if needle:
                from app.utils.text import fold_fa
                rows = [r for r in rows if needle in fold_fa(r["party"] or "").lower()]
            out[name] = rows[: args.limit]
            out[f"{name}_count"] = len(rows)
            out[f"{name}_total"] = plain(sum((r["balance"] for r in rows), 0))
        if needle and not any(out.get(f"{n}_count") for n in want):
            out["note"] = f"No balance for {args.party!r} in the books: either settled or not a party the ledger names."
        return out


def register_invoice_tools(registry) -> None:
    registry.register(ListInvoices())
    registry.register(GetPartyBalances())
    registry.register(GetInvoice())
    registry.register(ProposeRecordInvoicePayment())
    registry.register(ProposeCreateInvoice())
