"""Execute and Undo services for AI-proposed actions.

These are **not** Claude tools — they're called by the FastAPI layer
when the user clicks Confirm or Undo in the chat UI. Keeping execute
and undo server-side (outside the tool catalogue) is the security
boundary: Claude proposes, the user authorises, the server commits.

Guarantees:

* **Idempotency.** Calling ``execute_proposal`` twice with the same
  ``confirmation_token`` returns the same audit-log entry without
  double-writing the ledger.
* **Expiry.** Proposals expire after a day (``PROPOSAL_TTL``, card_life);
  expired tokens raise ``ProposalExpired``.
* **Audit.** Every successful execute writes one ``audit_logs`` row
  with ``actor_source='ai-assistant'``, the original ``user_message``,
  the ``tool_name``, and the ``confirmation_token``. The orchestrator
  + chat UI never write to the audit log — only this module does.
* **Quick undo removes the entry.** Within ``UNDO_WINDOW`` the
  just-confirmed transaction is soft-deleted (``deleted_at``) and a paired
  ``undo`` audit row is written — the books read as if it was never
  recorded, while the audit log keeps the full story. Only an entry dated
  in a closed period is undone via a compensating entry instead.
* **Persistent reverse via compensating entry.** After the window,
  ``reverse_action`` builds a reversing journal (via the existing
  ``LedgerService.reverse_journal_entry``) and writes the same paired
  audit row. Neither path edits the original lines.
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.transactions import _load_transaction_with_lines
from app.services.ledger_posting import create_transaction_from_payload as _create_transaction_from_payload
from app.models.ai_accountant import AIProposal
from app.models.audit_log import AuditLog
from app.models.transaction import Transaction
from app.schemas.entity import EntityLink
from app.schemas.transaction import TransactionCreate, TransactionLineCreate
from app.services.reporting.ledger_service import LedgerService
from app.core.money import json_dumps, plain

from app.services.ai_accountant.card_life import PROPOSAL_TTL, lapsed  # noqa: E402 — a day (BP1)
# The quick one-click undo window in the chat. Lengthened from 30s to 120s so
# the countdown doesn't expire while the user is still reading the receipt
# (AI-7). After it closes the user still has a persistent ``reverse_action``
# (no time limit) for recourse, so this is just the "instant" path.
UNDO_WINDOW = timedelta(seconds=120)


# ---------------------------------------------------------------------------
# Exceptions — surfaced as HTTP errors by the API layer
# ---------------------------------------------------------------------------


class ProposalNotFound(Exception): ...
class ProposalExpired(Exception): ...
class ProposalCancelled(Exception): ...
class PermissionDenied(Exception): ...


class ApprovalRequired(Exception):
    """Above the company's approval threshold: the proposal now waits for
    someone else who can approve (guardrails, roadmap §5.6)."""

    def __init__(self, info: dict):
        super().__init__(info.get("detail", "Sent for approval."))
        self.info = info
class UndoWindowClosed(Exception): ...
class UndoNotApplicable(Exception): ...


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------


@dataclass
class ExecutionResult:
    transaction_id: str | None
    audit_log_id: str
    confirmation_token: str
    tool_name: str
    idempotent: bool  # True when this call was a re-execute (no new write)


@dataclass
class UndoResult:
    original_transaction_id: str
    reversal_transaction_id: str | None
    audit_log_id: str
    # "deleted"  — the quick undo removed the just-created entry (soft delete)
    # "reversed" — a compensating entry was posted (persistent reverse, or a
    #              quick undo whose entry sits in a closed period)
    mode: str = "reversed"


# ---------------------------------------------------------------------------
# Execute
# ---------------------------------------------------------------------------


def _resolve_proposal(db: Session, token: str, *, lock: bool = False) -> AIProposal:
    """The proposal behind a confirmation token. ``lock`` holds its row until
    the commit: two confirms of one card (a double tap, the web and the phone)
    both read ``pending`` and both posted the entry (review 2026-11-16) — with
    the lock the second waits, then finds it ``executed``."""
    try:
        token_uuid = uuid.UUID(token)
    except (ValueError, TypeError):
        raise ProposalNotFound(f"Invalid confirmation_token format: {token!r}")
    q = select(AIProposal).where(AIProposal.confirmation_token == token_uuid)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    row = db.execute(q).scalar_one_or_none()
    if row is None:
        raise ProposalNotFound(f"No proposal found for token {token}")
    return row


def _entry_print(tool_input: dict | None) -> tuple | None:
    """What a journal card records, to tell one entry made twice: the date, the currency and the lines."""
    p = tool_input or {}
    lines = p.get("lines") or []
    if not lines:
        return None
    try:
        drawn = sorted((str(ln.get("account_code")), plain(ln.get("debit") or 0), plain(ln.get("credit") or 0))
                       for ln in lines)
    except (TypeError, ValueError, ArithmeticError):
        return None
    return (str(p.get("date") or ""), str(p.get("currency") or "").upper(), tuple(drawn))


def _recorded_by_later_card(db: Session, proposal: AIProposal) -> bool:
    """A card made later in the same conversation already recorded this very entry.

    Cards wait a day now (card_life); a card read late was typed again and its new card confirmed, so the
    old one, still showing Confirm, would record it a second time (production chats, 2026-10-22, BP2)."""
    if proposal.tool_name != "propose_create_transaction" or not proposal.session_id:
        return False
    mine = _entry_print(proposal.tool_input)
    if mine is None:
        return False
    later = db.execute(select(AIProposal).where(
        AIProposal.session_id == proposal.session_id, AIProposal.tool_name == proposal.tool_name,
        AIProposal.status == "executed", AIProposal.created_at > proposal.created_at,
        AIProposal.id != proposal.id)).scalars().all()
    def said(p: AIProposal) -> set[str]:
        # the same words typed again, or the same description: a taxi each way at the same fare is two entries
        return {" ".join(str(t or "").split()) for t in (p.user_message, (p.tool_input or {}).get("description"))} - {""}
    return any(_entry_print(other.tool_input) == mine and said(other) & said(proposal) for other in later)


def execute_proposal(
    db: Session,
    *,
    confirmation_token: str,
    actor_user_id: str,
    actor_username: str | None = None,
    ip_address: str | None = None,
) -> ExecutionResult:
    """Commit a pending proposal under the given user's authority.

    Server-side enforcement:
      * The proposal must belong to the requesting user (the brief says
        the AI inherits the calling user's permissions — we enforce that
        here, not in the system prompt).
      * Status must be ``pending``. A second call with the same token
        returns the original audit-log entry (idempotent).
      * Older than a day → ``ProposalExpired``; recorded already by a later card → ``ProposalCancelled``.
    """
    proposal = _resolve_proposal(db, confirmation_token, lock=True)

    if proposal.user_id != actor_user_id:
        raise PermissionDenied(
            "This proposal belongs to a different user. Only the user who "
            "created the proposal can execute it."
        )

    # Idempotent re-execute: return the original audit-log row.
    if proposal.status == "executed":
        existing_audit_id = str(proposal.executed_audit_id) if proposal.executed_audit_id else ""
        existing_audit = (
            db.execute(select(AuditLog).where(AuditLog.id == proposal.executed_audit_id))
            .scalar_one_or_none()
            if proposal.executed_audit_id else None
        )
        return ExecutionResult(
            transaction_id=(existing_audit.entity_id if existing_audit else None),
            audit_log_id=existing_audit_id,
            confirmation_token=str(proposal.confirmation_token),
            tool_name=proposal.tool_name,
            idempotent=True,
        )

    if proposal.status == "cancelled":
        raise ProposalCancelled("This proposal was cancelled — cannot execute."
                                + (" It was rejected by an approver." if proposal.approval_status == "rejected" else ""))

    # Two-person approval: above the threshold the requester's Confirm sends
    # it for approval instead (approve_proposal executes it).
    from app.services.ai_accountant import guardrails
    if proposal.approval_status == "requested":
        if guardrails.approval_expired(proposal):
            proposal.status = "expired"
            db.commit()
            raise ProposalExpired("The approval request expired; ask the assistant to draft it again.")
        raise ApprovalRequired(guardrails.request_approval(db, proposal))

    # Expiry check (a day from creation, card_life).
    if lapsed(proposal.created_at):
        proposal.status = "expired"
        db.commit()
        raise ProposalExpired(
            f"Proposal expired (created {proposal.created_at.isoformat()}, TTL "
            f"{int(PROPOSAL_TTL.total_seconds())}s). Ask the assistant to draft a new one."
        )
    if _recorded_by_later_card(db, proposal):
        proposal.status = "cancelled"
        db.commit()
        raise ProposalCancelled("A later card in this conversation already recorded this entry; confirming this "
                                "one too would record it twice.")

    if guardrails.needs_approval(db, proposal):
        info = guardrails.request_approval(db, proposal)
        db.commit()
        raise ApprovalRequired(info)

    from app.services.transaction_versions import versions_of_changes
    with versions_of_changes(db, user_id=actor_user_id, username=actor_username):     # each entry's history (CI4)
        txn_id, audit_id = _dispatch(db, proposal, actor_user_id=actor_user_id, actor_username=actor_username,
                                     ip_address=ip_address)

    # Mark the proposal executed inside the same DB transaction.
    proposal.status = "executed"
    proposal.executed_at = datetime.now(timezone.utc)
    proposal.executed_audit_id = uuid.UUID(audit_id)
    db.commit()

    return ExecutionResult(
        transaction_id=txn_id,
        audit_log_id=audit_id,
        confirmation_token=str(proposal.confirmation_token),
        tool_name=proposal.tool_name,
        idempotent=False,
    )


def approve_proposal(db: Session, *, confirmation_token: str, approver_user_id: str,
                     approver_username: str | None = None, ip_address: str | None = None) -> ExecutionResult:
    """The second person: execute a proposal waiting for approval, as the
    approver. The requester can't approve their own."""
    from app.services.ai_accountant import guardrails
    from app.services.audit_service import log_audit_event
    proposal = _resolve_proposal(db, confirmation_token, lock=True)
    if proposal.status != "pending" or proposal.approval_status != "requested":
        raise ProposalCancelled("This proposal is not waiting for approval.")
    if str(proposal.user_id) == str(approver_user_id):
        raise PermissionDenied("You asked for this one — someone else has to approve it.")
    if guardrails.approval_expired(proposal):
        proposal.status = "expired"
        db.commit()
        raise ProposalExpired("The approval request expired; ask the assistant to draft it again.")
    proposal.approval_status = "approved"
    proposal.approved_by = str(approver_user_id)
    proposal.approved_at = datetime.now(timezone.utc)
    from app.services.transaction_versions import versions_of_changes
    with versions_of_changes(db, user_id=approver_user_id, username=approver_username):
        txn_id, audit_id = _dispatch(db, proposal, actor_user_id=approver_user_id, actor_username=approver_username,
                                     ip_address=ip_address)
    proposal.status = "executed"
    proposal.executed_at = datetime.now(timezone.utc)
    proposal.executed_audit_id = uuid.UUID(audit_id)
    log_audit_event(db, action="approve", entity_type="ai_proposal", entity_id=str(proposal.id),
                    detail=json_dumps({"tool": proposal.tool_name, "amount": proposal.amount,
                                       "requested_by": proposal.user_id, "approved_by": approver_user_id,
                                       "executed_audit_id": audit_id, "transaction_id": txn_id}),
                    user_id=approver_user_id, username=approver_username, ip_address=ip_address)
    db.commit()
    return ExecutionResult(transaction_id=txn_id, audit_log_id=audit_id,
                           confirmation_token=str(proposal.confirmation_token), tool_name=proposal.tool_name,
                           idempotent=False)


def cancel_proposal(db: Session, *, confirmation_token: str, actor_user_id: str) -> AIProposal:
    """The person who asked discards a card (roadmap ROADMAP_ANDROID_CHAT
    P0.4). Only a pending proposal is cancelled; cancelling twice is fine; a
    confirmed one can't be (undo or reverse it instead)."""
    proposal = _resolve_proposal(db, confirmation_token)
    if str(proposal.user_id) != str(actor_user_id):
        raise PermissionDenied("This proposal belongs to a different user.")
    if proposal.status == "cancelled":
        return proposal
    if proposal.status != "pending":
        raise ProposalCancelled("This proposal was already confirmed — undo or reverse it instead.")
    proposal.status = "cancelled"
    if proposal.approval_status == "requested":
        proposal.approval_status = "withdrawn"
    db.commit()
    return proposal


def reject_proposal(db: Session, *, confirmation_token: str, approver_user_id: str,
                    approver_username: str | None = None, note: str | None = None) -> AIProposal:
    from app.services.audit_service import log_audit_event
    proposal = _resolve_proposal(db, confirmation_token)
    if proposal.status != "pending" or proposal.approval_status != "requested":
        raise ProposalCancelled("This proposal is not waiting for approval.")
    if str(proposal.user_id) == str(approver_user_id):
        raise PermissionDenied("You asked for this one — someone else decides on it.")
    proposal.status = "cancelled"
    proposal.approval_status = "rejected"
    proposal.approved_by = str(approver_user_id)
    proposal.approved_at = datetime.now(timezone.utc)
    proposal.approval_note = (note or "").strip()[:1000] or None
    log_audit_event(db, action="reject", entity_type="ai_proposal", entity_id=str(proposal.id),
                    detail=json_dumps({"tool": proposal.tool_name, "amount": proposal.amount,
                                       "requested_by": proposal.user_id, "rejected_by": approver_user_id,
                                       "note": proposal.approval_note}),
                    user_id=approver_user_id, username=approver_username)
    db.commit()
    return proposal


def _dispatch(db: Session, proposal: AIProposal, *, actor_user_id: str, actor_username: str | None,
              ip_address: str | None) -> tuple[str | None, str]:
    """Run a proposal's executor; returns (transaction_id, audit_log_id)."""
    # Dispatch by tool_name. Only the v1 scope (create_transaction) is
    # implemented; add elif branches as new proposal tools land.
    if proposal.tool_name == "propose_create_transaction":
        txn_id, audit_id = _execute_create_transaction(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name == "propose_create_entity":
        txn_id, audit_id = _execute_create_entity(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name == "propose_update_entity":
        txn_id, audit_id = _execute_update_entity(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name in (
        "propose_log_time", "propose_create_project",
        "propose_set_billable_rate", "propose_create_invoice_from_time",
    ):
        from app.services.ai_accountant.time_execute import execute_time_proposal
        txn_id, audit_id = execute_time_proposal(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name in (
        "propose_shareholder_contribution", "propose_capital_increase",
        "propose_declare_dividend", "propose_shareholder_current_account",
    ):
        from app.services.ai_accountant.equity_execute import execute_equity_proposal
        txn_id, audit_id = execute_equity_proposal(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name in (
        "propose_record_invoice_payment", "propose_create_invoice",
        "propose_settle_commitment", "propose_bounce_cheque", "propose_create_cheque", "propose_cheque_step",
    ):
        from app.services.ai_accountant.invoice_execute import execute_invoice_proposal
        txn_id, audit_id = execute_invoice_proposal(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name in (
        "propose_run_payroll", "propose_post_pay_run", "propose_pay_pay_run", "propose_set_budget",
    ):
        from app.services.ai_accountant.payroll_execute import execute_payroll_proposal
        txn_id, audit_id = execute_payroll_proposal(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name in ("propose_lock_period", "propose_create_recurring_rule"):
        from app.services.ai_accountant.ops_execute import execute_ops_proposal
        txn_id, audit_id = execute_ops_proposal(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name in ("propose_money_place", "propose_books_currency", "propose_rename_place",
                                "propose_currency_exchange", "propose_empty_place", "propose_counted_place"):
        from app.services.ai_accountant.money_places import execute_money_proposal
        txn_id, audit_id = execute_money_proposal(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name == "propose_change_date":
        from app.services.ai_accountant.date_tools import execute_change_date
        txn_id, audit_id = execute_change_date(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name == "propose_savings_goal":
        from app.services.ai_accountant.afford_tools import execute_savings_goal
        txn_id, audit_id = execute_savings_goal(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name == "propose_review_prefs":
        from app.services.ai_accountant.review_tools import execute_review_prefs
        txn_id, audit_id = execute_review_prefs(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name == "propose_post_statement":
        from app.services.ai_accountant.statement_posting import execute_statement_posting
        txn_id, audit_id = execute_statement_posting(
            db, proposal,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    elif proposal.tool_name == "propose_remember_preference":
        from app.services.ai_accountant.time_execute import _audit
        from app.services.learned_preferences import remember
        p = dict(proposal.tool_input or {})
        pref = remember(db, p["description"], account_code=p.get("account_code"),
                        entity_id=p.get("entity_id"), source="chat")
        if pref is None:
            raise ValueError("that wording is too generic to remember")
        txn_id = None
        audit_id = _audit(db, proposal, entity_type="learned_preference", entity_id=str(pref.id),
                          detail={"description": p["description"], "account_code": p.get("account_code"),
                                  "entity": p.get("entity_name")},
                          actor_user_id=actor_user_id, actor_username=actor_username, ip_address=ip_address)
    else:
        raise ProposalNotFound(
            f"No executor for tool {proposal.tool_name!r} — this tool's "
            f"execute path has not been implemented yet."
        )
    return txn_id, audit_id


def _execute_create_transaction(
    db: Session,
    proposal: AIProposal,
    *,
    actor_user_id: str,
    actor_username: str | None,
    ip_address: str | None,
) -> tuple[str, str]:
    """Run the propose_create_transaction payload through the existing
    transaction-creation path. Returns (transaction_id, audit_log_id)."""
    payload_dict = dict(proposal.tool_input)  # JSONB → dict

    # Build a TransactionCreate from the saved dict. The schema fields
    # match the ProposeCreateTransactionInput we persisted.
    try:
        payload = TransactionCreate(
            date=payload_dict["date"],
            description=payload_dict.get("description"),
            reference=payload_dict.get("reference"),
            currency=payload_dict.get("currency"),       # None → the company's base currency
            lines=[
                TransactionLineCreate(
                    account_code=ln["account_code"],
                    debit=plain(ln.get("debit", 0)),
                    credit=plain(ln.get("credit", 0)),
                    line_description=ln.get("line_description"),
                )
                for ln in payload_dict.get("lines", [])
            ],
            entity_links=[
                EntityLink(entity_id=link["entity_id"], role=link["role"])
                for link in payload_dict.get("entity_links", [])
            ],
            attachment_ids=payload_dict.get("attachment_ids", []) or [],
        )
    except Exception as e:
        # Catch any pydantic / KeyError; treat as a bad payload.
        raise HTTPException(
            status_code=400,
            detail=f"Stored proposal payload is malformed: {e}",
        ) from e

    # A proposal that posts a bank-statement row must not post it twice: if
    # the row was already posted (from the Bank Statements page, or an earlier
    # card) refuse before touching the ledger.
    statement_row = None
    if payload_dict.get("bank_statement_row_id"):
        from app.models.bank_statement import BankStatementRow

        try:
            statement_row = db.get(BankStatementRow, uuid.UUID(str(payload_dict["bank_statement_row_id"])))
        except (ValueError, TypeError):
            statement_row = None
        if statement_row is not None:
            if statement_row.created_transaction_id is not None:
                raise HTTPException(
                    status_code=409,
                    detail="This bank statement row has already been posted to the books.",
                )
            if statement_row.recon_status == "duplicate":
                raise HTTPException(
                    status_code=409,
                    detail="This bank statement row was imported earlier and must not be posted again.",
                )

    transaction = _create_transaction_from_payload(db, payload)
    db.flush()

    if statement_row is not None:
        statement_row.created_transaction_id = transaction.id
        statement_row.recon_status = "matched"
        statement_row.user_approved = True
        # the last row posted from its card closes the statement, as the batch approval does: it stayed
        # "reviewing" after every row was in the books (chat review 2026-11-10, scenario CA2)
        from app.models.bank_statement import BankStatement, BankStatementRow
        from app.services.ai_accountant.statement_posting import _CLOSED_STATUSES
        db.flush()
        stmt = db.get(BankStatement, statement_row.statement_id)
        if stmt is not None and all(r.recon_status in _CLOSED_STATUSES for r in db.execute(
                select(BankStatementRow).where(BankStatementRow.statement_id == stmt.id)).scalars()):
            stmt.status = "approved"

    # Create any new entities folded into this proposal, then link them to the
    # transaction by role. Master-data writes only happen here (post-Confirm).
    from app.models.entity import TransactionEntity
    from app.services.ai_accountant.entity_create import create_entity, normalize_entity_type
    created_entities: list[dict[str, str]] = []
    for ne in payload_dict.get("new_entities", []) or []:
        etype = normalize_entity_type(ne.get("type"))
        res = create_entity(
            db, name=ne.get("name", ""), type_=etype,
            existing_account_code=ne.get("existing_account_code"),
        )
        role = (ne.get("role") or etype).strip().lower()
        db.add(TransactionEntity(transaction_id=transaction.id, entity_id=res.entity.id, role=role))
        created_entities.append({
            "entity_id": str(res.entity.id), "name": res.entity.name,
            "type": res.entity.type, "created": res.created,
            "account_code": res.account_code,
        })

    db.flush()
    db.refresh(transaction)
    _load_transaction_with_lines(db, transaction)

    # Audit row — actor_source='ai-assistant' so future filters can
    # pick out AI-initiated writes.
    audit = AuditLog(
        action="create",
        entity_type="transaction",
        entity_id=str(transaction.id),
        user_id=actor_user_id,
        username=actor_username,
        ip_address=ip_address,
        actor_source="ai-assistant",
        session_id=proposal.session_id,
        tool_name=proposal.tool_name,
        confirmation_token=proposal.confirmation_token,
        user_message=proposal.user_message,
        detail=json.dumps(
            {
                "transaction_id": str(transaction.id),
                "date": transaction.date.isoformat(),
                "description": transaction.description,
                "currency": transaction.currency,
                "created_entities": created_entities,
                "tool_input": payload_dict,
            },
            default=str,
        ),
    )
    db.add(audit)
    db.flush()
    db.refresh(audit)

    return str(transaction.id), str(audit.id)


def _execute_create_entity(
    db: Session,
    proposal: AIProposal,
    *,
    actor_user_id: str,
    actor_username: str | None,
    ip_address: str | None,
) -> tuple[str | None, str]:
    """Create a standalone entity (client/supplier/employee/bank) from a
    confirmed propose_create_entity. Returns (None, audit_log_id) — there is no
    transaction, so the windowed undo (transaction-only) doesn't apply."""
    from app.services.ai_accountant.entity_create import EntityCreateError, create_entity

    payload_dict = dict(proposal.tool_input)
    from app.api.entities import check_ir_ids, check_party_trn     # an Iranian party's economic code (issue #3)
    check_ir_ids(db, None, (payload_dict.get("details") or {}).get("economic_code"))
    if (payload_dict.get("details") or {}).get("tax_id"):     # a TRN-like tax id in an AE book (#141), format-checked
        payload_dict["details"] = {**payload_dict["details"],
                                   "tax_id": check_party_trn(db, payload_dict["details"]["tax_id"])}
    try:
        res = create_entity(
            db,
            name=payload_dict.get("name", ""),
            type_=payload_dict.get("type", "supplier"),
            existing_account_code=payload_dict.get("existing_account_code"),
            details=payload_dict.get("details"),
        )
    except EntityCreateError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    audit = AuditLog(
        action="create",
        entity_type="entity",
        entity_id=str(res.entity.id),
        user_id=actor_user_id,
        username=actor_username,
        ip_address=ip_address,
        actor_source="ai-assistant",
        session_id=proposal.session_id,
        tool_name=proposal.tool_name,
        confirmation_token=proposal.confirmation_token,
        user_message=proposal.user_message,
        detail=json.dumps(
            {
                "entity_id": str(res.entity.id),
                "name": res.entity.name,
                "type": res.entity.type,
                "code": res.entity.code,
                "account_code": res.account_code,
                "account_created": res.account_created,
                "reused_existing": not res.created,
            },
            default=str,
        ),
    )
    db.add(audit)
    db.flush()
    db.refresh(audit)
    return None, str(audit.id)


def _execute_update_entity(
    db: Session,
    proposal: AIProposal,
    *,
    actor_user_id: str,
    actor_username: str | None,
    ip_address: str | None,
) -> tuple[str | None, str]:
    """Apply a confirmed propose_update_entity (rename / retype). Returns
    (None, audit_log_id) — no transaction is involved."""
    from app.models.entity import Entity
    from app.services.ai_accountant.entity_create import _VALID_TYPES, rename_bank_account_with

    payload_dict = dict(proposal.tool_input)
    try:
        entity = db.get(Entity, uuid.UUID(str(payload_dict.get("entity_id"))))
    except (ValueError, TypeError):
        entity = None
    if entity is None:
        raise HTTPException(status_code=404, detail="Entity no longer exists.")
    from app.api.entities import check_ir_ids, check_party_trn     # an Iranian party's economic code (issue #3)
    check_ir_ids(db, None, (payload_dict.get("details") or {}).get("economic_code"))
    if (payload_dict.get("details") or {}).get("tax_id"):     # a TRN-like tax id in an AE book (#141), format-checked
        payload_dict["details"] = {**payload_dict["details"],
                                   "tax_id": check_party_trn(db, payload_dict["details"]["tax_id"])}

    old_name, old_type = entity.name, entity.type
    new_name = (payload_dict.get("new_name") or "").strip() or None
    new_type = (payload_dict.get("new_type") or "").strip().lower() or None
    if new_type and new_type not in _VALID_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid entity type {new_type!r}.")
    if new_name:
        entity.name = new_name
        rename_bank_account_with(db, entity, old_name)
    if new_type:
        entity.type = new_type
    # Fill contact/bank details on the SAME record (e.g. completing an imported
    # entity's IBAN/address). Explicit updates overwrite; this is confirm-gated.
    details = payload_dict.get("details") or {}
    if details:
        from app.services.ai_accountant.entity_create import _apply_details
        _apply_details(entity, details, only_blank=False)
    db.flush()

    audit = AuditLog(
        action="update",
        entity_type="entity",
        entity_id=str(entity.id),
        user_id=actor_user_id,
        username=actor_username,
        ip_address=ip_address,
        actor_source="ai-assistant",
        session_id=proposal.session_id,
        tool_name=proposal.tool_name,
        confirmation_token=proposal.confirmation_token,
        user_message=proposal.user_message,
        detail=json.dumps(
            {
                "entity_id": str(entity.id),
                "old_name": old_name, "new_name": entity.name,
                "old_type": old_type, "new_type": entity.type,
                "details": details,
            },
            default=str,
        ),
    )
    db.add(audit)
    db.flush()
    db.refresh(audit)
    return None, str(audit.id)


# ---------------------------------------------------------------------------
# Undo
# ---------------------------------------------------------------------------


def _resolve_undoable_audit(db: Session, audit_log_id: str, actor_user_id: str) -> AuditLog:
    """Load + authorise an audit row for reversal. Shared by the windowed
    undo and the persistent reverse paths."""
    try:
        audit_uuid = uuid.UUID(audit_log_id)
    except (ValueError, TypeError):
        raise UndoNotApplicable(f"Invalid audit_log_id: {audit_log_id!r}")
    audit = db.execute(
        select(AuditLog).where(AuditLog.id == audit_uuid)
    ).scalar_one_or_none()
    if audit is None:
        raise UndoNotApplicable(f"No audit row {audit_log_id}")
    if audit.user_id != actor_user_id:
        raise PermissionDenied("Only the user who initiated the write can reverse it.")
    if audit.actor_source != "ai-assistant":
        raise UndoNotApplicable(
            "Reverse is only supported for AI-initiated writes (actor_source='ai-assistant')."
        )
    if audit.entity_type == "payment" and audit.action == "create":
        return audit                           # a payment on an invoice (_perform_payment_undo)
    if audit.entity_type in ("statement_posting", "currency_exchange", "transaction_dates") and audit.action == "create":
        return audit                           # every entry the card posted (undo_entries)
    if audit.entity_type != "transaction" or audit.action != "create":
        raise UndoNotApplicable(
            f"Reverse is only implemented for transaction creates (got "
            f"action={audit.action!r}, entity_type={audit.entity_type!r})."
        )
    return audit


def _already_reversed(db: Session, transaction_id: str) -> bool:
    """True if a prior undo/reverse already compensated this transaction —
    guards against stacking multiple reversals on one entry."""
    return db.execute(
        select(AuditLog.id).where(
            AuditLog.action == "undo",
            AuditLog.entity_type == "transaction",
            AuditLog.entity_id == transaction_id,
        )
    ).first() is not None


def _perform_reversal(
    db: Session,
    audit: AuditLog,
    *,
    actor_user_id: str,
    actor_username: str | None,
    ip_address: str | None,
    tool_name: str,
) -> UndoResult:
    """Build the compensating journal entry for ``audit``'s transaction and
    write a paired audit row. The original is never edited or deleted."""
    if not audit.entity_id:
        raise UndoNotApplicable("Audit row is missing entity_id.")
    try:
        original_txn_uuid = uuid.UUID(audit.entity_id)
    except (ValueError, TypeError) as e:
        raise UndoNotApplicable(f"Invalid transaction ID on audit row: {e}") from e

    if _already_reversed(db, str(original_txn_uuid)):
        raise UndoNotApplicable("This entry has already been undone or reversed.")

    original = db.execute(
        select(Transaction).where(Transaction.id == original_txn_uuid)
    ).scalar_one_or_none()
    if original is None or original.deleted_at is not None:
        raise UndoNotApplicable("Original transaction no longer exists (already undone?).")

    from app.services.statement_import import release_statement_rows

    release_statement_rows(db, original.id)
    svc = LedgerService(db)
    reversal = svc.reverse_journal_entry(
        transaction_id=original_txn_uuid,
        reverse_date=None,
        reference=f"REVERSAL of {original.reference or original.id}",
        description=f"AI reversal — reverses {original.description or original.id}",
        mark_undo=False,                       # the undo row below carries the actor
    )

    undo_audit = AuditLog(
        action="undo",
        entity_type="transaction",
        entity_id=str(original_txn_uuid),
        user_id=actor_user_id,
        username=actor_username,
        ip_address=ip_address,
        actor_source="ai-assistant",
        session_id=audit.session_id,
        tool_name=tool_name,
        confirmation_token=audit.confirmation_token,
        user_message=audit.user_message,
        detail=json.dumps(
            {
                "reversed_audit_id": str(audit.id),
                "reversal_transaction_id": str(reversal.transaction_id),
            },
            default=str,
        ),
    )
    db.add(undo_audit)
    db.commit()
    db.refresh(undo_audit)

    return UndoResult(
        original_transaction_id=str(original_txn_uuid),
        reversal_transaction_id=str(reversal.transaction_id),
        audit_log_id=str(undo_audit.id),
        mode="reversed",
    )


def _perform_delete(
    db: Session,
    audit: AuditLog,
    *,
    actor_user_id: str,
    actor_username: str | None,
    ip_address: str | None,
) -> UndoResult:
    """Quick undo: soft-delete the entry the assistant just created.

    Within the undo window the entry is seconds old and nothing else can have
    built on it, so the honest correction is to make it disappear from the
    books (QA feedback: a "REVERSAL of …" pair for an entry the user never
    meant to record only clutters the ledger). The row stays in the database
    with ``deleted_at`` set — every report already excludes soft-deleted
    journals, and the audit log keeps both the create and the undo — and the
    same paired ``undo`` audit row is written so the "already undone" guards
    behave exactly as for a reversal.
    """
    if not audit.entity_id:
        raise UndoNotApplicable("Audit row is missing entity_id.")
    try:
        original_txn_uuid = uuid.UUID(audit.entity_id)
    except (ValueError, TypeError) as e:
        raise UndoNotApplicable(f"Invalid transaction ID on audit row: {e}") from e

    if _already_reversed(db, str(original_txn_uuid)):
        raise UndoNotApplicable("This entry has already been undone or reversed.")

    original = db.execute(
        select(Transaction).where(Transaction.id == original_txn_uuid)
    ).scalar_one_or_none()
    if original is None or original.deleted_at is not None:
        raise UndoNotApplicable("Original transaction no longer exists (already undone?).")

    original.deleted_at = datetime.now(timezone.utc)
    from app.services.statement_import import release_statement_rows

    release_statement_rows(db, original.id)
    undo_audit = AuditLog(
        action="undo",
        entity_type="transaction",
        entity_id=str(original_txn_uuid),
        user_id=actor_user_id,
        username=actor_username,
        ip_address=ip_address,
        actor_source="ai-assistant",
        session_id=audit.session_id,
        tool_name="undo_action",
        confirmation_token=audit.confirmation_token,
        user_message=audit.user_message,
        detail=json.dumps(
            {
                "mode": "deleted",
                "undone_audit_id": str(audit.id),
                "deleted_transaction_id": str(original_txn_uuid),
            },
            default=str,
        ),
    )
    db.add(undo_audit)
    db.commit()
    db.refresh(undo_audit)
    try:
        from app.api.reports import invalidate_dashboard_cache

        invalidate_dashboard_cache()
    except Exception:  # pragma: no cover - cache is best effort
        pass

    return UndoResult(
        original_transaction_id=str(original_txn_uuid),
        reversal_transaction_id=None,
        audit_log_id=str(undo_audit.id),
        mode="deleted",
    )


def undo_entries(db: Session, audit: AuditLog, ids: list[str], *, actor_user_id: str, actor_username: str | None,
                 ip_address: str | None, delete: bool, tool_name: str, describe, before_each=None,
                 gone: str = "These entries have already been undone or reversed.") -> UndoResult:
    """Every entry one card posted, taken back together: soft-deleted inside the undo window and an open
    period, else reversed. A statement's vouchers (undo_statement_posting) and an exchange's two entries,
    one in each currency (money_places, scenario AZ1). The caller commits."""
    import json

    from app.models.transaction import Transaction
    from app.services.period_service import get_closed_period
    from app.services.reporting.ledger_service import LedgerService

    live = [t for t in (db.get(Transaction, uuid.UUID(i)) for i in ids)
            if t is not None and t.deleted_at is None and not _already_reversed(db, str(t.id))]
    if not live:
        raise UndoNotApplicable(gone)
    locked = get_closed_period(db)
    mode = "deleted" if delete else "reversed"
    last_reversal = None
    for txn in live:
        if before_each is not None:
            before_each(txn)
        if delete and not (locked is not None and txn.date <= locked):
            txn.deleted_at = datetime.now(timezone.utc)
        else:
            mode = "reversed"
            last_reversal = LedgerService(db).reverse_journal_entry(
                transaction_id=txn.id, reverse_date=None, reference=f"REVERSAL of {txn.reference or txn.id}",
                description=describe(txn), mark_undo=False,
            ).transaction_id
        db.add(AuditLog(action="undo", entity_type="transaction", entity_id=str(txn.id), user_id=actor_user_id,
                        username=actor_username, ip_address=ip_address, actor_source="ai-assistant",
                        session_id=audit.session_id, tool_name=tool_name, confirmation_token=audit.confirmation_token,
                        user_message=audit.user_message, detail=json.dumps({audit.entity_type: str(audit.id)})))
    return UndoResult(original_transaction_id=str(live[0].id),
                      reversal_transaction_id=str(last_reversal) if last_reversal else None,
                      audit_log_id=str(audit.id), mode=mode)


def _versioned(fn):
    """The entries an undo or a reversal touches get their versions in each entry's history (CI4)."""
    import functools

    @functools.wraps(fn)
    def wrapper(db: Session, *args, **kw):
        from app.services.transaction_versions import versions_of_changes
        with versions_of_changes(db, user_id=kw.get("actor_user_id"), username=kw.get("actor_username")):
            result = fn(db, *args, **kw)
        db.commit()
        return result
    return wrapper


@_versioned
def undo_action(
    db: Session,
    *,
    audit_log_id: str,
    actor_user_id: str,
    actor_username: str | None = None,
    ip_address: str | None = None,
    undo_window: timedelta | None = None,
) -> UndoResult:
    """Quick one-click undo of an AI-initiated write.

    Within the undo window the just-created entry is **soft-deleted** — it
    vanishes from every report as if it had never been confirmed, and the
    audit log keeps the paired ``create`` + ``undo`` rows. The only time the
    quick undo falls back to a compensating entry is when the entry's date
    already sits in a closed period (deleting from a locked period would
    change closed figures), in which case ``mode`` says ``"reversed"``.

    Constraints:
      * The audit row must be ``actor_source='ai-assistant'`` and
        ``entity_type='transaction'``.
      * Must be within the undo window (``UNDO_WINDOW`` default).
      * The original row's transaction must still exist and not already
        be undone or reversed.

    Once the window closes use ``reverse_action`` instead — a compensating
    entry, no time limit (AI-7).
    """
    audit = _resolve_undoable_audit(db, audit_log_id, actor_user_id)

    window = undo_window or UNDO_WINDOW
    ts = audit.timestamp
    if ts and ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    if ts and datetime.now(timezone.utc) - ts > window:
        raise UndoWindowClosed(
            f"Undo window of {int(window.total_seconds())}s has closed. "
            f"Reverse the entry via the Reverse action instead."
        )

    if audit.entity_type == "payment":
        return _perform_payment_undo(db, audit, actor_user_id=actor_user_id, actor_username=actor_username,
                                     ip_address=ip_address, tool_name="undo_action", delete=True)
    if audit.entity_type == "statement_posting":
        from app.services.ai_accountant.statement_posting import undo_statement_posting
        return undo_statement_posting(db, audit, actor_user_id=actor_user_id, actor_username=actor_username,
                                      ip_address=ip_address, delete=True, tool_name="undo_action")
    if audit.entity_type == "currency_exchange":
        from app.services.ai_accountant.money_places import undo_exchange
        return undo_exchange(db, audit, actor_user_id=actor_user_id, actor_username=actor_username,
                             ip_address=ip_address, delete=True, tool_name="undo_action")
    if audit.entity_type == "transaction_dates":
        from app.services.ai_accountant.date_tools import undo_change_date
        return undo_change_date(db, audit, actor_user_id=actor_user_id, actor_username=actor_username,
                                ip_address=ip_address, tool_name="undo_action")
    if _entry_in_closed_period(db, audit):
        result = _perform_reversal(
            db, audit,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
            tool_name="undo_action",
        )
    else:
        result = _perform_delete(
            db, audit,
            actor_user_id=actor_user_id,
            actor_username=actor_username,
            ip_address=ip_address,
        )
    _reopen_closed_place(db, audit)
    return result


def _reopen_closed_place(db: Session, audit: AuditLog) -> None:
    """A place emptied and closed by the card is open again once its money is back (scenario BV3)."""
    try:
        detail = json.loads(audit.detail or "{}") if isinstance(audit.detail, str) else (audit.detail or {})
    except ValueError:
        return
    if not detail.get("closed") or not detail.get("emptied"):
        return
    from app.models.account import Account
    acc = db.execute(select(Account).where(Account.code == detail["emptied"])).scalars().first()
    if acc is not None and not acc.is_active:
        acc.is_active = True
        db.commit()


def _entry_in_closed_period(db: Session, audit: AuditLog) -> bool:
    """True when the transaction behind ``audit`` is dated inside a locked
    period — the quick undo then must not delete it."""
    from app.services.period_service import get_closed_period

    try:
        txn = db.get(Transaction, uuid.UUID(str(audit.entity_id)))
    except (ValueError, TypeError):
        return False
    if txn is None:
        return False
    locked_through = get_closed_period(db)
    return locked_through is not None and txn.date <= locked_through


@_versioned
def reverse_action(
    db: Session,
    *,
    audit_log_id: str,
    actor_user_id: str,
    actor_username: str | None = None,
    ip_address: str | None = None,
) -> UndoResult:
    """Persistent reversal of an AI-initiated write — the same compensating
    entry as ``undo_action`` but with **no time limit** (AI-7). This is the
    recourse after the quick undo window closes, so the user never has to
    fall back to manual deletion. Guarded so an entry can't be reversed
    twice.
    """
    audit = _resolve_undoable_audit(db, audit_log_id, actor_user_id)
    if audit.entity_type == "payment":
        return _perform_payment_undo(db, audit, actor_user_id=actor_user_id, actor_username=actor_username,
                                     ip_address=ip_address, tool_name="reverse_action", delete=False)
    if audit.entity_type == "statement_posting":
        from app.services.ai_accountant.statement_posting import undo_statement_posting
        return undo_statement_posting(db, audit, actor_user_id=actor_user_id, actor_username=actor_username,
                                      ip_address=ip_address, delete=False, tool_name="reverse_action")
    if audit.entity_type == "currency_exchange":
        from app.services.ai_accountant.money_places import undo_exchange
        return undo_exchange(db, audit, actor_user_id=actor_user_id, actor_username=actor_username,
                             ip_address=ip_address, delete=False, tool_name="reverse_action")
    if audit.entity_type == "transaction_dates":
        from app.services.ai_accountant.date_tools import undo_change_date
        return undo_change_date(db, audit, actor_user_id=actor_user_id, actor_username=actor_username,
                                ip_address=ip_address, tool_name="reverse_action")
    result = _perform_reversal(
        db, audit,
        actor_user_id=actor_user_id,
        actor_username=actor_username,
        ip_address=ip_address,
        tool_name="reverse_action",
    )
    _reopen_closed_place(db, audit)
    return result


def _perform_payment_undo(
    db: Session,
    audit: AuditLog,
    *,
    actor_user_id: str,
    actor_username: str | None,
    ip_address: str | None,
    tool_name: str,
    delete: bool,
) -> UndoResult:
    """Undo a payment the assistant recorded on an invoice: its entry goes
    (soft-deleted inside the undo window and an open period, else a
    compensating entry), the payment comes off the invoice so its balance
    reopens, and a statement row it posted is offered again. Undo only knew
    vouchers, so the phone's Undo under a payment card failed (phone QA,
    2026-10-12)."""
    from app.api.invoices import _refuse_if_cheque, detach_payment
    from app.models.invoice import Invoice
    from app.models.payment import Payment
    from app.services.book_text import bt
    from app.services.statement_import import release_statement_rows

    try:
        payment = db.get(Payment, uuid.UUID(str(audit.entity_id)))
    except (ValueError, TypeError):
        payment = None
    if payment is None or payment.transaction_id is None:
        raise UndoNotApplicable("This payment has already been undone or reversed.")
    txn_id = payment.transaction_id
    if _already_reversed(db, str(txn_id)):
        raise UndoNotApplicable("This entry has already been undone or reversed.")
    try:
        _refuse_if_cheque(db, payment)
    except HTTPException as e:
        raise UndoNotApplicable(str(e.detail)) from e
    inv = db.get(Invoice, payment.invoice_id, with_for_update=True)
    original = db.get(Transaction, txn_id)
    if inv is None or original is None or original.deleted_at is not None:
        raise UndoNotApplicable("Original transaction no longer exists (already undone?).")

    from app.services.period_service import get_closed_period
    locked = get_closed_period(db)
    delete = delete and not (locked is not None and original.date <= locked)
    release_statement_rows(db, txn_id)
    reversal_id = None
    if delete:
        original.deleted_at = datetime.now(timezone.utc)
    else:
        reversal_id = LedgerService(db).reverse_journal_entry(
            transaction_id=txn_id, reverse_date=None,
            reference=f"REVERSAL of {original.reference or txn_id}",
            description=bt(db, "reversed_payment", number=inv.number),
            mark_undo=False,                   # the undo row below carries the actor
        ).transaction_id
    detach_payment(db, inv, payment)
    undo_audit = AuditLog(
        action="undo", entity_type="transaction", entity_id=str(txn_id),
        user_id=actor_user_id, username=actor_username, ip_address=ip_address,
        actor_source="ai-assistant", session_id=audit.session_id, tool_name=tool_name,
        confirmation_token=audit.confirmation_token, user_message=audit.user_message,
        detail=json.dumps({"mode": "deleted" if delete else "reversed", "undone_audit_id": str(audit.id),
                           "payment_id": str(audit.entity_id), "invoice": inv.number,
                           "transaction_id": str(txn_id)}, default=str),
    )
    db.add(undo_audit)
    db.commit()
    db.refresh(undo_audit)
    try:
        from app.api.reports import invalidate_dashboard_cache

        invalidate_dashboard_cache()
    except Exception:  # pragma: no cover - cache is best effort
        pass
    return UndoResult(
        original_transaction_id=str(txn_id),
        reversal_transaction_id=str(reversal_id) if reversal_id else None,
        audit_log_id=str(undo_audit.id),
        mode="deleted" if delete else "reversed",
    )
