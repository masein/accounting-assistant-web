from __future__ import annotations

import re
from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.http_headers import content_disposition
from app.db.session import get_db
from app.models.entity import Entity
from app.services.audit_service import log_audit_event
from app.schemas.entity import (
    EntityCreate,
    EntityRead,
    EntityResolveRequest,
    EntityResolveResponse,
    EntityResolvedItem,
    EntityUpdate,
)

from app.utils.ir_ids import valid_economic_code, valid_party_national_id
from app.utils.text import fold_fa, fold_search, fold_search_sql, fold_sql  # noqa: E402

router = APIRouter(prefix="/entities", tags=["entities"])


def _get_or_create_entity(db: Session, role: str, name: str) -> Entity:
    """Find entity by type and name (case-insensitive), or create. role 'payee' -> type 'employee'."""
    name = name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Entity name is empty")
    role = role.strip().lower()
    entity_type = role if role in ("client", "bank", "employee", "supplier") else "employee"
    existing = (
        db.execute(
            select(Entity).where(
                Entity.type == entity_type,
                fold_sql(Entity.name).ilike(fold_fa(name)),
            )
        )
        .scalars().first()
    )
    if existing:
        return existing
    entity = Entity(type=entity_type, name=name)
    db.add(entity)
    db.flush()
    return entity


@router.get("", response_model=list[EntityRead])
def list_entities(
    type: str | None = Query(None, description="Filter by type: client, bank, employee, supplier"),
    search: str | None = Query(None, description="Filter by name (substring, case-insensitive)"),
    db: Session = Depends(get_db),
) -> list[EntityRead]:
    q = select(Entity).order_by(Entity.type, Entity.name)
    if type:
        q = q.where(Entity.type == type.strip().lower())
    if search and search.strip():
        q = q.where(fold_search_sql(Entity.name).ilike(f"%{fold_search(search.strip())}%"))
    entities = db.execute(q).scalars().all()
    # a party made from an account shows that account's code (scenario X2)
    from app.models.account import Account
    own = {e.account_id for e in entities if e.account_id}
    codes = dict(db.execute(select(Account.id, Account.code).where(Account.id.in_(own))).all()) if own else {}
    out = []
    for e in entities:
        read = EntityRead.model_validate(e)
        read.account_code = codes.get(e.account_id)
        out.append(_strip_for_actor(read))
    return out


# Entities are readable with reports:read so a viewer can label dashboards,
# but a viewer must not get bank account numbers, IBANs or national ids
# (production QA 2026-09-24) — the fields and the rule are app.core.redaction.
def _strip_for_actor(read: EntityRead) -> EntityRead:
    from app.core.redaction import IDENTITY_FIELDS, may_see_identity
    if may_see_identity():
        return read
    for f in IDENTITY_FIELDS:
        if getattr(read, f, None) is not None:
            setattr(read, f, None)
    return read


@router.post("/resolve", response_model=EntityResolveResponse)
def resolve_entities(
    payload: EntityResolveRequest,
    db: Session = Depends(get_db),
) -> EntityResolveResponse:
    """
    Resolve mentions to entity ids (get-or-create by type + name).
    Use when you have free-text mentions and need entity_ids for linking or dropdowns.
    """
    resolved: list[EntityResolvedItem] = []
    for m in payload.mentions:
        role = (m.role or "").strip().lower()
        name = (m.name or "").strip()
        if not role or not name:
            continue
        if role not in ("client", "bank", "payee", "supplier"):
            continue
        entity = _get_or_create_entity(db, role, name)
        resolved.append(EntityResolvedItem(role=role, name=name, entity_id=entity.id))
    db.commit()
    return EntityResolveResponse(resolved=resolved)


# client = customer; supplier = vendor/contractor; employee = staff;
# shareholder = equity holder (سهامدار — profit distribution / capital, NOT
# payroll); bank = a bank counterparty (the company's own bank ACCOUNT gets its
# own GL account — see the bank auto-link below).
VALID_ENTITY_TYPES = ("client", "bank", "employee", "supplier", "shareholder")


def check_ir_ids(db: Session, national_id: str | None, economic_code: str | None) -> None:
    """An Iranian company's party ids are checked here (422), not by the tax
    organisation when the invoice is sent (issue #3). Other countries use
    these fields for their own ids, so only an IR company is checked. The
    assistant's party cards come here too (app/services/ai_accountant)."""
    nid = (national_id or "").strip()
    econ = (economic_code or "").strip()
    if not (nid or econ):
        return
    from app.services.locale_service import get_reporting_locale
    if (get_reporting_locale(db) or "").lower() != "ir":
        return
    if nid and not valid_party_national_id(nid):
        raise HTTPException(status_code=422, detail="The national id is not valid: a person's national code has "
                            "10 digits and a company's national id 11, with a matching check digit.")
    if econ and not valid_economic_code(econ):
        raise HTTPException(status_code=422, detail="The economic code is not valid: a company's is its 11-digit "
                            "national id, a person's a 10-digit national code or a 12- or 14-digit code.")


# A TRN typed with a country or "TRN" prefix (AE100123456700003, TRN 100123456700003) (#141)
_TRN_PREFIX = re.compile(r"(?:AE|TRN)[:\-]?")
# what looks like an attempt at a TRN: only digits, or 10 or more digits in a row at the start (#141)
_TRN_LIKE = re.compile(r"[0-9]+$|[0-9]{10}")


def check_party_trn(db: Session, tax_id: str | None) -> str | None:
    """In an Emirati company, a party tax id that looks like a TRN (only digits,
    or a leading 'AE'/'TRN' prefix) must have the TRN format, 15 digits (422
    otherwise), and is returned as those digits, without spaces, dashes or
    prefix. This is only a format check: it can't tell a UAE TRN from another
    country's 15-digit number. Other tax ids (a GB reverse-charge supplier's VAT
    number, an Indian GSTIN, a US EIN like 12-3456789) and other countries'
    parties are kept as typed (#141)."""
    from app.api.company_profile import VAT_NUMBER_FORMATS
    from app.services.locale_service import get_reporting_locale
    raw = re.sub(r"\s+", "", tax_id or "").upper()
    if not raw or get_reporting_locale(db) != "ae":
        return tax_id
    prefix = _TRN_PREFIX.match(raw)
    body = raw[prefix.end():] if prefix else raw
    pattern, wanted = VAT_NUMBER_FORMATS["ae"]
    digits = body.replace("-", "")
    if pattern.fullmatch(digits):
        return digits
    if prefix or _TRN_LIKE.match(body):
        raise HTTPException(status_code=422, detail=f"The VAT number must be {wanted}.")
    return tax_id


@router.post("", response_model=EntityRead, status_code=201)
def create_entity(
    payload: EntityCreate,
    db: Session = Depends(get_db),
) -> EntityRead:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Entity name is empty")
    typ = payload.type.strip().lower()
    if typ not in VALID_ENTITY_TYPES:
        raise HTTPException(status_code=400, detail="Invalid entity type")
    check_ir_ids(db, payload.national_id, payload.economic_code)
    payload.tax_id = check_party_trn(db, payload.tax_id)
    code = payload.code.strip() if payload.code else None
    if not payload.allow_duplicate:
        twin = db.execute(
            select(Entity).where(Entity.type == typ, func.lower(fold_sql(Entity.name)) == fold_fa(name).lower())
        ).scalars().first()
        if twin is not None:
            raise HTTPException(
                status_code=409,
                detail=f"A {typ} named '{twin.name}' already exists (id {twin.id}). "
                       "Use it, or send allow_duplicate=true to create another one on purpose.",
            )
    if typ == "bank":
        # The company's bank ACCOUNT is a ledger account, not just a person:
        # link (or create) its own GL cash account (سرفصل) so payments can
        # post against it — same as the AI create path.
        from app.services.ai_accountant.entity_create import (
            EntityCreateError, _resolve_bank_account,
        )
        if code:
            _check_bank_code(db, code)
        try:
            code, _created = _resolve_bank_account(db, name, code, None)
        except EntityCreateError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
    entity = Entity(
        type=typ,
        name=name,
        code=code,
    )
    for f in ("legal_name", "address", "email", "phone", "website", "tax_id",
              "economic_code", "national_id", "province", "city", "postal_code",
              "bank_name", "account_holder", "account_number", "iban", "sort_code",
              "contact_person", "payment_terms", "currency", "notes"):
        setattr(entity, f, getattr(payload, f, None))
    db.add(entity)
    db.commit()
    db.refresh(entity)
    return EntityRead.model_validate(entity)


def _check_bank_code(db: Session, code: str) -> None:
    """A bank party's code is its ledger account. One typed in must be a cash
    or bank account: «۳۰۱» was silently replaced with a new 1111 (deep browser
    test, 2026-10-02, finding #22), and an existing non-bank account (capital,
    say) would have been taken as the bank's."""
    from app.models.account import Account
    from app.services.account_resolver import resolve_account_code
    from app.services.statement_import import bank_account_choices
    code = code.strip()
    if db.execute(select(Account.id).where(Account.code == code)).first() is None:
        raise HTTPException(status_code=422, detail=f"There is no account {code}. Leave the code empty to open a bank account for this bank.")
    roots = {c["code"] for c in bank_account_choices(db)}
    try:
        roots.add(resolve_account_code(db, "cash"))
    except Exception:  # noqa: BLE001 — no cash account in this chart
        pass
    from app.services.chart_codes import class_of                  # under a root by class (AN2)
    if not any(code == r or code.startswith(r) or (class_of(code) or "").startswith(class_of(r) or r) for r in roots if r):
        raise HTTPException(status_code=422, detail=f"Account {code} isn't a bank or cash account. Leave the code empty to open one for this bank.")


class _AccountPick(BaseModel):
    account_id: UUID
    type: str = Field(..., max_length=32, description="client, supplier, employee or shareholder")
    name: str | None = Field(None, max_length=256, description="Defaults to the account's name")


class FromAccounts(BaseModel):
    accounts: list[_AccountPick] = Field(..., min_length=1, max_length=500)


@router.get("/account-candidates")
def account_candidates(db: Session = Depends(get_db)) -> dict:
    """The chart's debtor and creditor accounts that could be parties (scenario X1): leaf
    accounts with entries on a receivable, payable, advance or loan line, not a bank's,
    not a posting role's, not a party's already."""
    from app.services.party_accounts import candidates
    return {"accounts": candidates(db)}


@router.post("/from-accounts", status_code=201)
def parties_from_accounts(payload: FromAccounts, db: Session = Depends(get_db)) -> dict:
    """Each picked account becomes a party tied to it, its past entries linked (scenario X2)."""
    from app.services.party_accounts import PartyAccountError, make_parties
    try:
        made = make_parties(db, [p.model_dump(mode="json") for p in payload.accounts])
    except PartyAccountError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(e)) from e
    for entity in made:
        log_audit_event(db, action="create", entity_type="entity", entity_id=str(entity.id),
                        detail=f"party {entity.name!r} made from account {entity.account_id}")
    db.commit()
    return {"created": [EntityRead.model_validate(e).model_dump(mode="json") for e in made]}


@router.get("/{entity_id}", response_model=EntityRead)
def get_entity(
    entity_id: UUID,
    db: Session = Depends(get_db),
) -> EntityRead:
    entity = db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")
    return _strip_for_actor(EntityRead.model_validate(entity))


@router.get("/{entity_id}/statement.pdf")
def entity_statement_pdf(
    entity_id: UUID,
    date_from: str | None = Query(None),
    date_to: str | None = Query(None),
    db: Session = Depends(get_db),
):
    """Branded account statement for a client: their invoices (debit) and
    payments (credit) with a running balance. Tenant-scoped → 404 cross-company."""
    from datetime import date
    from fastapi.responses import Response
    from app.core.redaction import redacted_entity
    from app.services.documents import render_statement_pdf

    entity = db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")

    def _parse(s, default):
        try:
            return date.fromisoformat(s) if s else default
        except ValueError:
            return default

    lo = _parse(date_from, date(date.today().year, 1, 1))
    hi = _parse(date_to, date.today())

    from app.services.document_mail import statement_events
    events, ccy = statement_events(db, entity, lo, hi)
    pdf = render_statement_pdf(db, redacted_entity(entity), events, (lo, hi), ccy or "")
    return Response(
        content=pdf, media_type="application/pdf",
        headers={"Content-Disposition": content_disposition(f'statement-{entity.name.replace(" ", "_")}.pdf', inline=True)},
    )



class StatementEmail(BaseModel):
    to: str | None = Field(None, max_length=512, description="Defaults to the party's e-mail")
    date_from: date | None = None
    date_to: date | None = None
    message: str | None = Field(None, max_length=2000)


@router.post("/{entity_id}/statement/email")
def email_statement(entity_id: UUID, payload: StatementEmail, db: Session = Depends(get_db)) -> dict:
    """E-mail the statement of account to the client or supplier (roadmap §4.9)."""
    from app.core.request_context import get_current_actor
    from app.services.document_mail import email_log, send_statement
    from app.services.invoice_mail import InvoiceMailError
    entity = db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")
    today = date.today()
    actor = get_current_actor()
    try:
        row = send_statement(db, entity, start=payload.date_from or date(today.year, 1, 1),
                             end=payload.date_to or today, to=payload.to, message=payload.message,
                             actor=getattr(actor, "username", None))
    except InvoiceMailError as e:
        raise HTTPException(status_code=e.status_code, detail=str(e))
    log_audit_event(db, action="email", entity_type="statement", entity_id=str(entity.id),
                    detail=f"Statement to {row.to_address}: {row.status}")
    db.commit()
    return {"status": row.status, "to": row.to_address, "error": row.error, "log": email_log(db, entity_id=entity.id)}


@router.get("/{entity_id}/emails")
def entity_emails(entity_id: UUID, db: Session = Depends(get_db)) -> list[dict]:
    """Statements e-mailed to this party."""
    from app.services.document_mail import email_log
    if not db.get(Entity, entity_id):
        raise HTTPException(status_code=404, detail="Entity not found")
    return email_log(db, entity_id=entity_id)

@router.patch("/{entity_id}", response_model=EntityRead)
def update_entity(
    entity_id: UUID,
    payload: EntityUpdate,
    db: Session = Depends(get_db),
) -> EntityRead:
    entity = db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")
    check_ir_ids(db, payload.national_id, payload.economic_code)
    payload.tax_id = check_party_trn(db, payload.tax_id)
    if payload.type is not None:
        typ = payload.type.strip().lower()
        if typ not in VALID_ENTITY_TYPES:
            raise HTTPException(status_code=400, detail="Invalid entity type")
        entity.type = typ
    old_name = entity.name
    if payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Entity name is empty")
        entity.name = name
    if payload.code is not None:
        entity.code = payload.code.strip() or None
    if entity.name != old_name:
        # a bank's own account follows its new name, as the chat's rename card does (AK7, deep test 2026-10-20)
        from app.services.ai_accountant.entity_create import rename_bank_account_with
        rename_bank_account_with(db, entity, old_name)
    for f in ("legal_name", "address", "email", "phone", "website", "tax_id",
              "economic_code", "national_id", "province", "city", "postal_code",
              "bank_name", "account_holder", "account_number", "iban", "sort_code",
              "contact_person", "payment_terms", "currency", "notes"):
        val = getattr(payload, f, None)
        if val is not None:
            setattr(entity, f, (val.strip() or None) if isinstance(val, str) else val)
    db.commit()
    db.refresh(entity)
    return EntityRead.model_validate(entity)


@router.delete("/{entity_id}", status_code=204)
def delete_entity(
    entity_id: UUID,
    db: Session = Depends(get_db),
) -> None:
    entity = db.get(Entity, entity_id)
    if not entity:
        raise HTTPException(status_code=404, detail="Entity not found")
    if entity.transaction_links:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete this entity because it is linked to transactions.",
        )
    db.delete(entity)
    db.commit()
