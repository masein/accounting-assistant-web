"""Proposal tools exposed to Claude.

Unlike read tools, these *register* a pending write — they do **not**
mutate the ledger. The flow per the design brief:

1. Claude calls ``propose_create_transaction`` with a fully-validated
   payload.
2. The tool persists the payload to ``ai_proposals`` and returns a
   ``confirmation_token`` (UUID) + a human-readable summary.
3. The orchestrator surfaces the summary to the user via the chat UI.
   The frontend renders the proposal as an inline action card.
4. The user clicks Confirm. The frontend calls
   ``POST /ai-accountant/execute`` with the token.
5. That endpoint (not in this file) commits the write in a single DB
   transaction, writes the audit log, and returns the receipt.
6. Calling ``execute`` twice with the same token is a no-op (the
   proposal row's ``status == 'executed'`` is the idempotency latch).

Tools in this file only do step 2 — register the proposal.

Currently implemented:

* ``propose_create_transaction`` — the v1 scope from the brief
  (Section 8 "Implementation order"). Future proposal tools
  (entity creation, invoice, mark-paid, soft-delete) follow the same
  pattern and can be added incrementally.
"""
from __future__ import annotations

import re

import logging
import uuid
from datetime import date as _date, datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.ai_accountant import AIProposal
from app.models.entity import Entity

from .base import BaseTool, ToolContext, ToolError, Replaceable
from app.services.locale_service import book_today

from .date_resolver import resolve_entry_date
from .entity_create import (
    EntityCreateError,
    _validate_name,
    any_staff_cost,
    classify_entity_type,
    normalize_entity_type,
)
from app.core.money import Money, grouped


logger = logging.getLogger(__name__)

from .card_life import PROPOSAL_TTL  # noqa: E402 — one TTL for every card

# Above this a proposed amount is digit garbage, never a real entry (the
# Asiatech OCR bug proposed 8.45e17). Shared definition with ocr_extract.
from app.services.ocr_extract import MAX_SANE_AMOUNT

# How far the proposed total may diverge from the closest source amount
# before we refuse to silently propose. 10× catches the "300 → 30,000"
# mis-scale and OCR digit-concatenation while tolerating aggregation.
_AMOUNT_DIVERGENCE_FACTOR = 10

# Phrases that opt a future-dated entry in as an intentional schedule (en +
# the fa/es/ar equivalents). Substring match on the user's message.
_SCHEDULED_TERMS = (
    "schedul", "future", "upcoming", "in advance", "post-dat", "postdat",
    "زمان‌بندی", "زمانبندی", "برنامه‌ریزی", "آینده", "programad", "agendad",
    "futur", "مجدول", "مستقبل",
)


def _mentions_scheduled(message: str | None, bank_names: tuple[str, ...] = ()) -> bool:
    """Whether the user said the entry is scheduled. A bank's name isn't the
    word: «آینده» is Bank Ayandeh, and «از بانک آینده» let a future-dated rent
    through as "scheduled" (AI QA on migrated books, 2026-10-12)."""
    from app.utils.text import fold_fa
    t = fold_fa((message or "").lower())
    t = re.sub(r"بانک[\s\u200c]*آینده", " ", t)
    for name in bank_names:
        if name:
            t = t.replace(fold_fa(name.lower()), " ")
    return any(term in t for term in _SCHEDULED_TERMS)


def _anchor_bank_leg(db, row, lines) -> None:
    """A bank-statement row posts to its statement's own bank account (the one
    the Bank statements page shows): money out credits it, money in debits it,
    by the row's amount. The model writes the lines and may pick the chart's
    generic bank, or another bank — a single bank/cash line on that side is
    moved to the statement's account; with none, the proposal is refused."""
    from app.models.bank_statement import BankStatement
    from app.services.cash_service import cash_account_predicate
    from app.services.locale_service import get_reporting_locale
    from app.services.statement_import import bank_account_choices, bank_account_for_statement
    stmt = db.get(BankStatement, row.statement_id)
    bank = bank_account_for_statement(db, stmt) if stmt is not None else None
    if not bank:
        return
    from app.core.money import plain
    amount = plain(row.debit or 0) or plain(row.credit or 0)
    money_out = (row.debit or 0) > 0
    on_side = [ln for ln in lines if plain((ln.credit if money_out else ln.debit) or 0) == amount]
    if any(ln.account_code == bank for ln in on_side):
        return
    cash = cash_account_predicate(get_reporting_locale(db))
    banks = {c["code"] for c in bank_account_choices(db)}
    wrong = [ln for ln in on_side if cash(ln.account_code) or ln.account_code in banks]
    if len(wrong) == 1:
        wrong[0].account_code = bank
        return
    raise ToolError(
        f"This row is on the statement of bank account {bank}: {'credit' if money_out else 'debit'} {bank} "
        f"with {grouped(amount)} (money {'out' if money_out else 'in'}), and put the other side on what the money was for.",
        code="statement_row_bank_leg",
    )


_MAGNITUDE = {"هزار": 1_000, "thousand": 1_000, "k": 1_000,
              "میلیون": 1_000_000, "ملیون": 1_000_000, "ميليون": 1_000_000, "million": 1_000_000, "mn": 1_000_000,
              "m": 1_000_000,
              "میلیارد": 1_000_000_000, "ميليارد": 1_000_000_000, "billion": 1_000_000_000, "bn": 1_000_000_000}
_MAG = "|".join(sorted(map(re.escape, _MAGNITUDE), key=len, reverse=True))
_TOMAN_TERM = re.compile(rf"(\d[\d,٬\.]*)\s*({_MAG})?", re.IGNORECASE)
# «۲۰ میلیون تومان», «۳ میلیارد و ۴۰۰ میلیون تومان», and in English: "640M Toman", "180million Toman", "42000 toman"
# (chat review 2026-11-10, scenario BS1: the English ones were never read as tomans)
# what a scanned statement's reader puts where it read no narration: «EMPTY», «-» (chat review 2026-11-10, CA3)
_NO_NARRATION = {"empty", "null", "none", "n/a", "na", "-", "—", "nan"}


def _usable_narration(text: str | None) -> bool:
    """A bank's narration worth keeping as the entry's description: words, not a reader's placeholder."""
    t = (text or "").strip()
    return bool(t) and t.lower() not in _NO_NARRATION and sum(ch.isalpha() for ch in t) >= 3


_TOMAN_AMOUNT = re.compile(
    rf"((?:\d[\d,٬\.]*\s*(?:{_MAG})\s*(?:و|and)\s*)*\d[\d,٬\.]*\s*(?:{_MAG})?)\s*(?:تومان|تومن|تومــان|tomans?)(?![a-z])",
    re.IGNORECASE)


def _toman_amounts(message: str | None) -> set:
    """The amounts the user wrote in tomans («۲۰ میلیون تومان» → 20,000,000; "640M Toman" → 640,000,000)."""
    from app.services.ocr_extract import coerce_amount, normalize_digits
    out = set()
    for m in _TOMAN_AMOUNT.finditer(normalize_digits(message or "")):
        total = 0
        for term in _TOMAN_TERM.finditer(m.group(1)):
            n = coerce_amount(term.group(1))
            if n:
                total += n * _MAGNITUDE.get((term.group(2) or "").lower(), 1)
        if total:
            out.add(total)
    return out


def _earlier_user_messages(ctx: ToolContext, n: int = 3) -> list[str]:
    """The user's last few messages of this chat before this one, from the last day: a day said there is the
    day of a follow-up that names none («proceed», «رقم همینه»: chat review 2026-11-10, BO3)."""
    from app.models.ai_accountant import AIChatMessage
    try:
        sid = uuid.UUID(str(ctx.chat_session_id)) if ctx.chat_session_id else None
    except (ValueError, TypeError):
        sid = None
    if sid is None:
        return []
    since = datetime.now(timezone.utc) - timedelta(days=1)
    rows = ctx.db.execute(
        select(AIChatMessage.content).where(AIChatMessage.session_id == sid, AIChatMessage.role == "user",
                                            AIChatMessage.created_at >= since)
        .order_by(AIChatMessage.created_at.desc(), AIChatMessage.id.desc()).limit(n + 1)).scalars().all()
    said = [str((c or {}).get("said") or (c or {}).get("text") or "").strip() for c in rows]
    if said and said[0] == (ctx.user_message or "").strip():
        said = said[1:]                          # the message being answered, already kept
    return [s for s in said[:n] if s]


def _replaced_card_date(ctx: ToolContext, replaces: str | None, tool_name: str) -> _date | None:
    """The date of the card a correction replaces (BO4): «نه، مبلغش ۱۲.۵ بود» names no day, and its card fell
    to today."""
    if not replaces:
        return None
    q = select(AIProposal).where(AIProposal.user_id == str(ctx.user_id))
    if str(replaces).strip().lower() == "previous":
        if not ctx.chat_session_id:
            return None
        q = q.where(AIProposal.session_id == str(ctx.chat_session_id), AIProposal.tool_name == tool_name) \
             .order_by(AIProposal.created_at.desc())
    else:
        try:
            q = q.where(AIProposal.confirmation_token == uuid.UUID(str(replaces)))
        except (ValueError, TypeError):
            return None
    card = ctx.db.execute(q.limit(1)).scalars().first()
    raw = (card.tool_input or {}).get("date") if card is not None else None
    try:
        return _date.fromisoformat(str(raw)[:10]) if raw else None
    except ValueError:
        return None


def _guard_toman(ctx: ToolContext, proposed_total) -> None:
    """A rial book's card for an amount the user gave in tomans must be ten
    times it: «قسط وام ۲۰ میلیون تومان» was carded at 20,000,000 rials (AI QA on
    migrated books, 2026-10-12). The amount guard let it through (both figures
    are "in the message")."""
    from app.services.fx_base import base_currency
    if base_currency(ctx.db) not in ("IRR",):
        return
    tomans = _toman_amounts(getattr(ctx, "user_message", None))
    if proposed_total in tomans and proposed_total * 10 not in tomans:
        from app.core.money import plain
        rials = plain(proposed_total * 10)
        raise ToolError(
            f"The user gave {grouped(proposed_total)} tomans, which is {grouped(rials)} rials — the books are in rials. "
            f"Propose {grouped(rials)}.", code="toman_not_converted")


# A currency the user named in their message: «ریال عمان», "dollars", «درهم»… («ریال» alone and «تومان» are the
# books' or a place's, and decided elsewhere)
_STATED_CURRENCY = (
    ("OMR", re.compile(r"ریال\s*(ی\s*)?عمان|\bOMR\b|omani ria?l|بیسه|baisa", re.IGNORECASE)),
    ("USD", re.compile(r"دلار|\bUSD\b|\$|\bdollars?\b", re.IGNORECASE)),
    ("AED", re.compile(r"درهم|\bAED\b|\bdirhams?\b", re.IGNORECASE)),
    ("EUR", re.compile(r"یورو|\bEUR\b|€|\beuros?\b", re.IGNORECASE)),
    ("GBP", re.compile(r"پوند|\bGBP\b|£|\bpounds?\b", re.IGNORECASE)),
    ("SAR", re.compile(r"ریال\s*(ی\s*)?سعودی|\bSAR\b", re.IGNORECASE)),
    ("TRY", re.compile(r"لیر|\bTRY\b|\blira\b", re.IGNORECASE)),
)


def _guard_stated_currency(ctx: ToolContext, args) -> None:
    """In a person's books, a card in another currency than the one the user named (the only one) is refused.
    «… ۲ ریال عمان … ۳ ریال عمان» moved between two categories came back with no currency — 6 IRR, not 6 OMR —
    and no place on it for the place guard to see (eval, 2026-10-22, scenario BA2)."""
    if getattr(ctx, "mode", "default") != "personal":
        return
    named = {code for code, pattern in _STATED_CURRENCY if pattern.search(getattr(ctx, "user_message", None) or "")}
    if len(named) != 1:
        return                                 # none, or several (an exchange, a rate): nothing to hold the card to
    from app.services.fx_base import base_currency
    (said,) = named
    ccy = (args.currency or base_currency(ctx.db) or "IRR").strip().upper()
    if ccy != said:
        raise ToolError(f"The user named {said} and only {said}; this card is in {ccy}. Propose it again in {said} "
                        f"(currency {said!r}), every amount as they wrote it — not a question for the user.",
                        code="stated_currency")


def _guard_people_direction(ctx: ToolContext, args) -> None:
    """In a person's books, a card can't take back money someone doesn't owe. «امیر به من ۶۰۰ ریال دیگه داد» —
    the user owed Amir 300 OMR — came as Cr «طلب از دیگران» (Amir paying back a debt he never had) and the reply
    said Amir would owe the user 300; it is 900 the user owes him (owner's phone, 2026-10-25, scenario BC1).
    Cr 1150 needs the person to owe the user that currency; Dr 2130 needs the user to owe the person."""
    if getattr(ctx, "mode", "default") != "personal":
        return
    from app.services.ai_accountant.personal_tools import MONEY_I_OWE, MONEY_OWED_TO_ME, people_balances
    from app.services.fx_base import base_currency
    took_back = [ln for ln in args.lines if (ln.account_code.startswith(MONEY_OWED_TO_ME) and ln.credit)
                 or (ln.account_code.startswith(MONEY_I_OWE) and ln.debit)]
    if not took_back:
        return
    names = []
    from app.models.entity import Entity
    for link in args.entity_links or []:
        try:
            ent = ctx.db.get(Entity, uuid.UUID(str(link.entity_id)))
        except (ValueError, TypeError):
            ent = None
        if ent is not None and ent.type != "bank":
            names.append(ent.name)
    names += [e.name for e in (args.new_entities or []) if getattr(e, "type", None) != "bank"]
    if not names:
        # the card names nobody yet (the end of the turn puts the person on it): the one the message names.
        # «امیر به من ۶۰۰ ریال دیگه داد» came with no one on it and slipped through (real model, 2026-10-25)
        from app.services.ai_accountant.money_places import _person_named
        if (named := _person_named(ctx)):
            names = [named]
    if len(names) != 1:
        return                                   # nobody, or several: the person isn't clear enough to hold to
    who = names[0]
    ccy = (args.currency or base_currency(ctx.db) or "IRR").strip().upper()
    found = people_balances(ctx.db, who).get("people") or []
    owes_you = sum(p["owes_you"].get(ccy, 0) for p in found)
    you_owe = sum(p["you_owe"].get(ccy, 0) for p in found)
    for ln in took_back:
        if ln.account_code.startswith(MONEY_OWED_TO_ME) and owes_you <= 0:
            owed = f"you owe {who} {grouped(you_owe)} {ccy}" if you_owe > 0 else f"nothing is owed between you in {ccy}"
            raise ToolError(
                f"{who} owes you nothing in {ccy} ({owed}), so money {who} gave you can't be paying you back: it is "
                f"more you owe {who}. Propose it again now: Dr the place it went to / Cr {MONEY_I_OWE} «بدهی به "
                f"دیگران», {who} on it — not a question for the user. After it, you owe {who} "
                f"{grouped(you_owe + ln.credit)} {ccy}.", code="people_direction")
        if ln.account_code.startswith(MONEY_I_OWE) and you_owe <= 0:
            owed = f"{who} owes you {grouped(owes_you)} {ccy}" if owes_you > 0 else f"nothing is owed between you in {ccy}"
            raise ToolError(
                f"You owe {who} nothing in {ccy} ({owed}), so money you gave {who} can't be paying {who} back: it is "
                f"more {who} owes you. Propose it again now: Dr {MONEY_OWED_TO_ME} «طلب از دیگران» / Cr the place it "
                f"came from, {who} on it — not a question for the user. After it, {who} owes you "
                f"{grouped(owes_you + ln.debit)} {ccy}.", code="people_direction")


def _guard_one_person_per_card(ctx: ToolContext, args) -> None:
    """In a person's books, a card on «بدهی به دیگران» / «طلب از دیگران» names one person: each person's balance
    takes an entry as the first person it names. A debt posted under the wrong person was «moved» with Dr 2130 /
    Cr 2130 naming both people; its two lines cancelled for the first and the second got nothing, while the user was
    told it moved (chat review 2026-11-30, #60)."""
    if getattr(ctx, "mode", "default") != "personal":
        return
    from app.services.ai_accountant.entity_create import normalize_match_name
    from app.services.ai_accountant.personal_tools import owed_between_people
    if not any(owed_between_people(ln.account_code) for ln in args.lines):
        return
    from app.models.entity import Entity
    names = []
    for link in args.entity_links or []:
        try:
            ent = ctx.db.get(Entity, uuid.UUID(str(link.entity_id)))
        except (ValueError, TypeError):
            ent = None
        if ent is not None and ent.type != "bank":
            names.append(ent.name)
    names += [e.name for e in (args.new_entities or []) if getattr(e, "type", None) != "bank"]
    people = {normalize_match_name(n): n for n in names}
    if len(people) < 2:
        return
    who = " and ".join(sorted(people.values()))
    raise ToolError(
        f"This card names {who}, but each card on «بدهی به دیگران» (2130) or «طلب از دیگران» (1150) counts for one "
        f"person only: the whole entry would go to one of them, and a move between two people would move nothing. "
        f"One card per person. To move a debt posted under the wrong person: propose_reverse_transaction for that "
        f"entry (query_ledger gives its transaction_id), then propose_create_transaction again with the same lines "
        f"and only the right person on it.",
        code="one_person_per_card")


def _between_you_and(ctx: ToolContext, args) -> dict | None:
    """In a person's books, for a card on «بدهی به دیگران» / «طلب از دیگران»: the person, what is owed now and
    once this card is posted, in the card's currency, worked out here."""
    if getattr(ctx, "mode", "default") != "personal":
        return None
    from app.core.money import plain
    from app.services.ai_accountant.personal_tools import MONEY_I_OWE, MONEY_OWED_TO_ME, people_balances
    from app.services.fx_base import base_currency
    owed = [ln for ln in args.lines if ln.account_code.startswith((MONEY_I_OWE, MONEY_OWED_TO_ME))]
    if not owed:
        return None
    from app.models.entity import Entity
    names = []
    for link in args.entity_links or []:
        try:
            ent = ctx.db.get(Entity, uuid.UUID(str(link.entity_id)))
        except (ValueError, TypeError):
            ent = None
        if ent is not None and ent.type != "bank":
            names.append(ent.name)
    names += [e.name for e in (args.new_entities or []) if getattr(e, "type", None) != "bank"]
    if not names:
        from app.services.ai_accountant.money_places import _person_named
        names = [n] if (n := _person_named(ctx)) else []
    if len(names) != 1:
        return None
    ccy = (args.currency or base_currency(ctx.db) or "IRR").strip().upper()
    found = people_balances(ctx.db, names[0]).get("people") or []
    you_owe = sum(p["you_owe"].get(ccy, 0) for p in found)
    owes_you = sum(p["owes_you"].get(ccy, 0) for p in found)
    for ln in owed:
        if ln.account_code.startswith(MONEY_I_OWE):
            you_owe += ln.credit - ln.debit
        else:
            owes_you += ln.debit - ln.credit
    now = {"you_owe": plain(sum(p["you_owe"].get(ccy, 0) for p in found)),
           "owes_you": plain(sum(p["owes_you"].get(ccy, 0) for p in found))}
    return {"person": names[0], "currency": ccy, "now": now,
            "once_posted": {"you_owe": plain(you_owe), "owes_you": plain(owes_you)},
            "say": "Asked what is owed: say both, now and once this card is posted."}


def _guard_place_currency(ctx: ToolContext, args) -> None:
    """In a person's books, money paid out of a place in a currency it has never held is refused with what it
    holds. «۷.۱ ریال از کیف پول قشنگم» from a wallet of Omani rials was carded as 7 IRR; 200 OMR "from the
    exchange" left a wallet of dollars and dirhams at −389.935 OMR, its exchange never recorded (owner's
    phone, 2026-10-22, scenario AZ3). An exchange card of this conversation counts as the money being there.
    Money coming in may be in any currency; a place with no entries yet takes any."""
    if getattr(ctx, "mode", "default") != "personal":
        return
    from sqlalchemy import func

    from app.models.account import Account
    from app.models.transaction import Transaction, TransactionLine
    from app.services.ai_accountant.cash_tools import cash_account_codes
    from app.services.ai_accountant.money_places import pending_exchanges_into
    from app.services.fx_base import base_currency
    from app.services.locale_service import get_reporting_locale
    ccy = (args.currency or base_currency(ctx.db) or "IRR").strip().upper()
    places = set(cash_account_codes(ctx.db, locale=get_reporting_locale(ctx.db), mode="personal"))
    for ln in args.lines:
        if not ln.credit or ln.account_code not in places:
            continue
        held = dict(ctx.db.execute(
            select(func.upper(Transaction.currency), func.count(TransactionLine.id))
            .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
            .join(Account, Account.id == TransactionLine.account_id)
            .where(Account.code == ln.account_code, Transaction.deleted_at.is_(None))
            .group_by(func.upper(Transaction.currency))).all())
        held = {(c or base_currency(ctx.db) or "IRR"): n for c, n in held.items()}
        session = getattr(ctx, "chat_session_id", None)
        if not held or ccy in held or pending_exchanges_into(ctx.db, session, ln.account_code, ccy):
            continue
        # what an exchange card of this conversation brings into it counts as held: the gym's 200 «ریال» from
        # the wallet the dollars were changed in are the Omani rials they became (scenario AZ2)
        coming = {c for c in ("OMR", "SAR", "QAR", "IRR", "AED", "USD", "EUR", "GBP")
                  if pending_exchanges_into(ctx.db, session, ln.account_code, c)}
        name = ctx.db.execute(select(Account.name).where(Account.code == ln.account_code)).scalar() or ln.account_code
        has = ", ".join(sorted(held))
        rials = [c for c in (set(held) | coming) if c in ("OMR", "SAR", "QAR", "IRR")]
        if len(rials) == 1 and ccy in ("OMR", "SAR", "QAR", "IRR"):
            (only,) = rials
            hint = (f"«ریال» paid from it means {only} — not a question for the user: propose this card again now "
                    f"in {only}, every amount exactly as the user wrote it (۷.۱ is 7.100, never 7). ")
        else:
            hint = ""
        raise ToolError(
            f"{ln.account_code} «{name}» holds {has} only — never {ccy}. {hint}If the user changed money into {ccy} "
            f"first, record that with propose_currency_exchange (then this card); otherwise ask which place it "
            f"came from.", code="place_currency")


def _guard_seed_accounts(ctx: ToolContext, lines) -> None:
    """A card on a seed-chart default the books never used, where the company
    keeps that role on its own account, is refused with the account to use.
    A migrated company keeps the seed chart beside its own: «۷۵ میلیون از ابر
    اروان واریز شد» credited the never-used seed 2120 «پیش‌دریافت از مشتریان»,
    not the company's 211201 (model benchmark, 2026-10-12). Books with no
    history yet go to the defaults as always."""
    from sqlalchemy import func
    from app.models.account import Account
    from app.models.transaction import Transaction, TransactionLine
    from app.services.account_resolver import POSTING_CODES, find_account_code
    from app.services.locale_service import get_reporting_locale
    used = dict(ctx.db.execute(
        select(TransactionLine.account_id, func.count())
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .where(Transaction.deleted_at.is_(None)).group_by(TransactionLine.account_id)).all())
    if sum(used.values()) < 30:
        return
    defaults = {code: role for role, code in
                POSTING_CODES.get((get_reporting_locale(ctx.db) or "default").lower(), POSTING_CODES["default"]).items()}
    accounts = {a.code: a for a in ctx.db.execute(select(Account)).scalars()}
    for ln in lines:
        acc = accounts.get(ln.account_code)
        role = defaults.get(ln.account_code)
        if acc is None or role is None or used.get(acc.id):
            continue
        own = find_account_code(ctx.db, role)
        mine = accounts.get(own) if own else None
        if mine is not None and own != ln.account_code and used.get(mine.id):
            raise ToolError(
                f"{acc.code} «{acc.name}» has never been used in these books; this company keeps that on "
                f"{mine.code} «{mine.name}». Propose with {mine.code} (or tell the user why {acc.code}).",
                code="unused_seed_account")


def _guard_amount(ctx: ToolContext, proposed_total, *, record_amount=None) -> None:
    """Block impossible or wildly-mismatched amounts before a proposal is
    registered. Raises ToolError (which the model surfaces to the user) so a
    bad figure is corrected/confirmed rather than one-click committed.

    ``record_amount`` is the amount of the record the card settles (a bank
    statement row): that record is the source, not whatever figures the
    message happens to hold — "review statement 1405/06" has none of the
    row amounts in it."""
    if proposed_total > MAX_SANE_AMOUNT:
        raise ToolError(
            f"Proposed amount {grouped(proposed_total)} is impossibly large and was "
            f"almost certainly mis-read. Re-read the document's labelled total "
            f"or ask the user for the correct amount before proposing.",
            code="amount_out_of_range",
        )
    from app.core.money import plain
    sources = [plain(record_amount)] if record_amount else \
        [plain(a) for a in (getattr(ctx, "source_amounts", None) or []) if a]
    if not sources or proposed_total <= 0:
        return
    # Pass if ANY source amount is within the divergence factor of the
    # proposal (handles aggregation across several source numbers).
    for src in sources:
        if src <= 0:
            continue
        hi, lo = max(proposed_total, src), min(proposed_total, src)
        if hi <= lo * _AMOUNT_DIVERGENCE_FACTOR:
            return
    closest = min(sources, key=lambda s: abs(s - proposed_total))
    tomans = sorted(_toman_amounts(getattr(ctx, "user_message", None)))
    # The user said tomans and the card is far off: say the rial figure (a fee in tomans was carded at a thousand
    # times its rials and refused three times with only the rough figure beside it, chat review 2026-11-10, BS2)
    said = "".join(f" The user said {grouped(t)} tomans, which is {grouped(plain(t * 10))} rials." for t in tomans[:3])
    raise ToolError(
        f"Proposed total {grouped(proposed_total)} does not match the amount found in "
        f"the source (~{grouped(closest)}).{said} Don't propose this figure — confirm the "
        f"correct amount with the user, or use the document's labelled total.",
        code="amount_mismatch",
    )


def _guard_move_made_already(ctx: ToolContext, args) -> None:
    """A move between two categories that the books already hold is not made again: three purchases moved from
    «خانواده و هدایا» to «لوازم و تعمیرات خانه» one day were moved a second time the next, and the books counted
    them twice (chat review 2026-11-10, scenario BU3). Counts the live entries of the last 60 days whose lines are
    only on the two accounts, net of any moved back."""
    if getattr(args, "again", False):
        return
    deb = [ln for ln in args.lines if ln.debit]
    cre = [ln for ln in args.lines if ln.credit]
    if len(deb) != 1 or len(cre) != 1 or deb[0].account_code == cre[0].account_code:
        return
    to_code, from_code = deb[0].account_code, cre[0].account_code
    from app.services.reporting.common import classify_account_code
    kinds = {classify_account_code(to_code), classify_account_code(from_code)}
    if len(kinds) != 1 or not kinds & {"EXPENSE", "REVENUE"}:
        return
    from app.core.money import plain
    from app.models.transaction import Transaction, TransactionLine
    ids = dict(ctx.db.execute(select(Account.code, Account.id).where(Account.code.in_([to_code, from_code]))).all())
    if len(ids) != 2:
        return
    ccy = (args.currency or "").strip().upper()
    since = datetime.now(timezone.utc) - timedelta(days=60)
    rows = ctx.db.execute(select(Transaction).where(
        Transaction.deleted_at.is_(None), Transaction.created_at >= since,
        Transaction.id.in_(select(TransactionLine.transaction_id).where(TransactionLine.account_id == ids[from_code]))
    ).order_by(Transaction.date, Transaction.created_at)).scalars().all()
    done = []
    for t in rows:
        if ccy and (t.currency or "").upper() != ccy:
            continue
        if any(ln.account_id not in (ids[to_code], ids[from_code]) for ln in t.lines):
            continue
        moved = sum(plain(ln.debit or 0) - plain(ln.credit or 0) for ln in t.lines if ln.account_id == ids[to_code])
        if moved:
            done.append((t, moved))
    total = plain(sum(m for _t, m in done))
    if total <= 0 or total < plain(deb[0].debit):
        return
    listed = "; ".join(f"{t.date.isoformat()} {grouped(plain(m))} «{(t.description or '')[:60]}»" for t, m in done[:5])
    raise ToolError(
        f"The books already move {grouped(total)} {ccy} from {from_code} to {to_code} ({listed}). This move looks "
        f"done: tell the user what is there and ask before moving it again — set again=true only when they say to.",
        code="move_already_made")


def _guard_own_transfer(ctx: ToolContext, args) -> None:
    """Money moved between two of the company's own banks is one card, crediting the bank it left and debiting the
    one it went to: «از دی شمال زدیم به حساب آینده غرب» was later booked as an expense from one bank and a
    receipt into the other (chat review 2026-11-10, scenario BT3). A fee taken with it (a smaller card from the
    bank it left) is let through."""
    if getattr(ctx, "mode", "default") == "personal":
        return
    from app.services.ai_accountant.named_banks import own_transfer
    from app.services.ai_accountant.orchestrator import _numbers_in_text
    moved = own_transfer(ctx.db, ctx.user_message)
    if moved is None:
        return
    src, dst = moved
    debit = {ln.account_code: ln.debit for ln in args.lines if ln.debit}
    credit = {ln.account_code: ln.credit for ln in args.lines if ln.credit}
    if credit.get(src) and debit.get(dst):
        return
    names = dict(ctx.db.execute(select(Account.code, Account.name).where(Account.code.in_([src, dst]))).all())
    shape = (f"credit {src} {names.get(src, '')} (the bank it left) and debit {dst} {names.get(dst, '')} (the bank "
             f"it went to) with the same amount")
    if debit.get(src) and credit.get(dst):
        raise ToolError(f"The money left {names.get(src, src)} for {names.get(dst, dst)}: {shape}.",
                        code="own_bank_transfer")
    total = sum(ln.debit for ln in args.lines)
    stated = [a for a in _numbers_in_text(ctx.user_message) if a]
    if stated and credit.get(src) and not debit.get(dst) and total * 2 < max(stated):
        return                                            # the fee of the transfer, from the bank it left
    raise ToolError(
        f"The user moved money between two of the company's own banks. That is one card: {shape} — not an expense "
        f"and a receipt. A fee taken with it is a debit to bank charges, credited to {src}.",
        code="own_bank_transfer")


def _guard_one_card_per_receipt(ctx: ToolContext, proposed_total) -> None:
    """Two receipts are two entries: two shops' receipts sent together became one card of their sum, with no
    reference (chat review 2026-11-10, scenario CB1)."""
    from itertools import combinations

    from app.core.money import plain
    docs = [plain(a) for a in (getattr(ctx, "document_amounts", None) or []) if a]
    total = plain(proposed_total)
    if len(docs) < 2 or total in docs:
        return
    for n in range(2, min(len(docs), 6) + 1):
        if any(plain(sum(c)) == total for c in combinations(docs, n)):
            raise ToolError(
                f"{grouped(total)} is the sum of {n} receipts. Each receipt is its own entry: one card per receipt, "
                "with its own total, date, vendor and its number as the reference, and its file in attachment_ids.",
                code="one_card_per_receipt")


def _guard_typed_over_document(ctx: ToolContext, proposed_total) -> None:
    """The figure the user typed beats a document's that is a tenth of it: an invoice printed in tomans was read
    as rials and carded so, while the user's own message gave the cheque, ten times it (chat review 2026-11-10,
    scenario BS4)."""
    from app.core.money import plain
    from app.services.ai_accountant.orchestrator import _numbers_in_text
    documents = {plain(a) for a in (getattr(ctx, "document_amounts", None) or []) if a}
    total = plain(proposed_total)
    if total not in documents:
        return
    typed = {plain(a) for a in _numbers_in_text(getattr(ctx, "user_message", None))}
    if total in typed or plain(total * 10) not in typed:
        return
    raise ToolError(
        f"The user typed {grouped(plain(total * 10))}; the document's {grouped(total)} is a tenth of it, so the "
        f"document is likely priced in tomans. Propose {grouped(plain(total * 10))}, the user's figure.",
        code="toman_not_converted")


def _guard_place_below_zero(ctx: ToolContext, args) -> None:
    """Cash doesn't go below zero (chat review 2026-11-23, CS1): «۱۰۰ ریال از پاکت جا به جا کردم به کیف پول قشنگم» was
    taken from «پاکت توی کشو», empty since a purchase took all of it a month before, and left it at −100 — the money
    was in the other envelope. In a person's books, a move between their own places that takes more from a wallet or
    an envelope (a place under 1120) than it held that day, in the card's currency, is refused: they named the wrong
    one. Spending isn't — a wallet's earlier money is often not all in the books («۳۰۰ ریال از کیف پول قشنگم دادم» for
    the gym), and the ledger marks a place that went below zero when its balance is in doubt (CS2). A place with
    nothing recorded in that currency yet is let through too."""
    if getattr(ctx, "mode", "default") != "personal":
        return
    if not any((ln.account_code or "").startswith("11") and ln.debit for ln in args.lines):
        return                                        # not a move between their own places
    from app.core.money import plain
    from app.models.transaction import Transaction, TransactionLine
    from app.services.fx_base import base_currency
    base = (base_currency(ctx.db) or "IRR").upper()
    ccy = (args.currency or base).strip().upper()
    taken: dict[str, Any] = {}
    for ln in args.lines:
        if (ln.account_code or "").startswith("112"):
            taken[ln.account_code] = plain(taken.get(ln.account_code, 0) + plain(ln.credit or 0) - plain(ln.debit or 0))
    same_ccy = func.upper(func.coalesce(Transaction.currency, base)) == ccy

    def held(account_id) -> tuple[int, Any]:
        n, net = ctx.db.execute(
            select(func.count(), func.coalesce(func.sum(TransactionLine.debit), 0) - func.coalesce(func.sum(TransactionLine.credit), 0))
            .select_from(TransactionLine).join(Transaction, Transaction.id == TransactionLine.transaction_id)
            .where(TransactionLine.account_id == account_id, Transaction.deleted_at.is_(None), same_ccy,
                   Transaction.date <= args.date)).one()
        return int(n or 0), plain(net or 0)

    def coming(code: str) -> Any:
        """What this conversation's cards not yet confirmed bring into the place: the gym paid from the Omani rials
        the dollars were changed into in the same message, both cards waiting (eval p_gym_exchange_fa, AZ2)."""
        from app.models.ai_accountant import AIProposal
        session = getattr(ctx, "chat_session_id", None)
        if not session:
            return 0
        total: Any = 0
        for row in ctx.db.execute(select(AIProposal).where(AIProposal.session_id == str(session),
                                                           AIProposal.status == "pending")).scalars():
            p = row.tool_input or {}
            if row.tool_name == "propose_currency_exchange":
                if p.get("to_code") == code and (p.get("to_currency") or "").upper() == ccy:
                    total = plain(total + plain(p.get("to_amount") or 0))
            elif row.tool_name == "propose_create_transaction" and (p.get("currency") or base).upper() == ccy:
                for ln in p.get("lines") or []:
                    if ln.get("account_code") == code:
                        total = plain(total + plain(ln.get("debit") or 0) - plain(ln.get("credit") or 0))
        return total

    for code, out in taken.items():
        if out <= 0:
            continue
        acc = ctx.db.execute(select(Account).where(Account.code == code)).scalars().first()
        if acc is None:
            continue
        n, there = held(acc.id)
        on_the_way = coming(code)
        if (not n and not on_the_way) or out <= plain(there + on_the_way):
            continue
        others = [a for a in ctx.db.execute(select(Account).where(Account.code.like("112%"), Account.code != code,
                                                                  Account.is_active.is_(True))).scalars()
                  if held(a.id)[1] >= out]
        where = "، ".join(f"«{a.name}» ({a.code})" for a in others[:4])
        raise ToolError(
            f"«{acc.name}» ({code}) held {grouped(max(there, 0))} {ccy} on {args.date}: {grouped(out)} {ccy} can't come "
            f"out of it — cash doesn't go below zero. The money came from another of their places"
            + (f" (holding enough: {where})" if where else "")
            + ", or there was more in it than the books know. Ask once with ask_with_choices which place it came from; "
            "record more in this one only if they say it held more.", code="place_below_zero")


def _guard_money_back(ctx: ToolContext, args) -> None:
    """In a person's books, money comes back only from where it went (owner's phone, 2026-11-14, scenario CC2):
    a «correction» into a wallet was credited to «متفرقه», where far less had been spent —
    the two amounts it «corrected» were already in the wallet; and money a company paid back for a purchase was
    credited to «طلب از دیگران», which nobody owed. A category is credited at most what was spent on it in the
    last year, in the card's currency; «طلب از دیگران» at most what is owed."""
    if getattr(ctx, "mode", "default") != "personal":
        return
    from app.core.money import plain
    from app.models.transaction import Transaction, TransactionLine
    from app.services.fx_base import base_currency
    from app.services.reporting.common import EXPENSE, classify_account_code
    base = (base_currency(ctx.db) or "IRR").upper()
    ccy = (args.currency or base).strip().upper()
    credited: dict[str, Any] = {}
    for ln in args.lines:
        if ln.credit:
            credited[ln.account_code] = plain(credited.get(ln.account_code, 0) + plain(ln.credit))
    debited = {ln.account_code for ln in args.lines if ln.debit}
    since = _date.today() - timedelta(days=365)
    for code, amount in credited.items():
        is_expense = classify_account_code(code) == EXPENSE
        if not is_expense and code != "1150":
            continue
        if is_expense and any(classify_account_code(c) == EXPENSE for c in debited):
            continue                                  # a move between categories: guarded on its own
        acc = ctx.db.execute(select(Account).where(Account.code == code)).scalars().first()
        if acc is None:
            continue
        q = (select(func.coalesce(func.sum(TransactionLine.debit), 0) - func.coalesce(func.sum(TransactionLine.credit), 0))
             .join(Transaction, Transaction.id == TransactionLine.transaction_id)
             .where(TransactionLine.account_id == acc.id, Transaction.deleted_at.is_(None),
                    func.upper(func.coalesce(Transaction.currency, base)) == ccy))
        if is_expense:
            q = q.where(Transaction.date >= since)
        there = plain(ctx.db.execute(q).scalar() or 0)
        if amount <= there:
            continue
        if is_expense:
            raise ToolError(
                f"{grouped(amount)} {ccy} back on «{acc.name}» ({code}), where {grouped(max(there, 0))} {ccy} was spent "
                f"in the last year. Money back is only for spending recorded there. Money that came in is income, from "
                f"a person, or from another place; a balance the user thinks is wrong is read again with "
                f"get_account_balance (each currency) — what they just recorded is already in it. Never a correction "
                f"card to reach the figure they expect.", code="more_back_than_spent")
        raise ToolError(
            f"«{acc.name}» holds {grouped(max(there, 0))} {ccy} owed to the user: {grouped(amount)} can't come back from "
            f"it. Money back for a purchase recorded as their spending (a company or a shop paying it back) is credited "
            f"to that purchase's category.", code="more_back_than_owed")


# Money-out / money-in cues for the direction guard. An outflow that wrongly
# debits the cash/bank account (a receipt) is the bug we correct.
_OUTFLOW_TERMS = ("paid", "pay ", "paying", "spent", "spend", "withdrew", "withdrawn",
                  "i pay", "we pay", "settle", "settled",
                  # …and in Persian, the user's own payments (chat review 2026-11-10, scenario BT4)
                  "پرداخت کردیم", "پرداخت کردم", "پرداختیم", "پرداخت شد از", "دادیم", "دادم", "خریدیم", "خریدم",
                  "برداشت کردیم", "برداشت کردم", "خرج کردیم", "خرج کردم", "هزینه کردیم")
_INFLOW_TERMS = ("received", "receive", "refund", "deposit", "deposited", "paid us",
                 "paid me", "paid into", "into the bank", "into our", "from a client",
                 "from client", "from a customer", "from customer", "reimbursed us",
                 "credited to",
                 "دریافت", "گرفتیم", "گرفتم", "واریز", "ریخت", "برگشت", "پس داد", "فروختیم", "فروختم",
                 "به حساب ما", "به حسابم", "به حساب شرکت")


def _cash_predicate_for(ctx: ToolContext):
    from app.services.cash_service import cash_account_predicate
    from app.services.locale_service import get_reporting_locale
    base = cash_account_predicate(get_reporting_locale(ctx.db))
    bank_code = None
    try:
        from app.services.account_resolver import resolve_account_code
        bank_code = resolve_account_code(ctx.db, "bank")
    except Exception:
        pass
    if getattr(ctx, "mode", "default") != "personal":
        # each bank's own account is the company's money too: Mellat on 1111 beside the chart's 1110 (BT4)
        from app.services.cash_service import company_cash_predicate
        company = company_cash_predicate(ctx.db)
        return lambda c: bool(base(c or "")) or (bank_code is not None and c == bank_code) or company(c or "")
    return lambda c: bool(base(c or "")) or (bank_code is not None and c == bank_code)


def _guard_direction(ctx: ToolContext, args) -> None:
    """Stop a reversed cash entry reaching Confirm. When the user clearly
    describes money LEAVING ("I paid …", "paid from the bank") but the proposed
    entry DEBITS the cash/bank account (the direction of a receipt), the whole
    entry was reversed — flip every line so the bank is credited (cash out).
    A supplier/contractor payee must not invert this. Inflows are left alone."""
    msg = (ctx.user_message or "").lower()
    if not msg:
        return
    outflow = any(term in msg for term in _OUTFLOW_TERMS)
    inflow = any(term in msg for term in _INFLOW_TERMS)
    if not outflow or inflow:
        return  # not an unambiguous payment

    is_cash = _cash_predicate_for(ctx)
    cash_lines = [ln for ln in args.lines if is_cash(ln.account_code)]
    if not cash_lines:
        return
    # A genuine payment credits cash. If every cash leg is DEBITED (and none
    # credited) the entry is reversed — flip all lines (keeps it balanced).
    if all(ln.debit > 0 for ln in cash_lines) and not any(ln.credit > 0 for ln in cash_lines):
        for ln in args.lines:
            ln.debit, ln.credit = ln.credit, ln.debit
        logger.info(
            "ai-accountant: auto-corrected reversed payment direction "
            "(message indicated outflow but cash was debited)."
        )


# A customer-receipt cue: money came in from a client/on an invoice.
_CUSTOMER_RECEIPT_TERMS = (
    "from client", "from a client", "from customer", "from a customer",
    "client paid", "customer paid", "paid us", "paid me", "for invoice",
    "on invoice", "invoice payment", "received from",
)


def _guard_receipt_account(ctx: ToolContext, args) -> None:
    """A customer RECEIPT must clear trade debtors (AR), not be credited to
    'sales returns' (a contra-revenue account for refunds). When the message is
    a customer receipt and a line CREDITS the sales-returns account, re-point
    that credit to trade debtors. A genuine refund DEBITS sales returns, so it
    is never touched. Skipped where the locale has no distinct returns account."""
    msg = (ctx.user_message or "").lower()
    if not msg:
        return
    inflow = any(term in msg for term in _INFLOW_TERMS)
    customer = any(term in msg for term in _CUSTOMER_RECEIPT_TERMS)
    if not inflow or not customer:
        return
    try:
        from app.services.account_resolver import resolve_account_code
        returns_code = resolve_account_code(ctx.db, "sales_returns")
        revenue_code = resolve_account_code(ctx.db, "revenue")
        ar_code = resolve_account_code(ctx.db, "ar")
    except Exception:
        return
    # If 'sales returns' isn't a distinct contra account (e.g. Iran maps it to
    # revenue), crediting it on a receipt is acceptable — nothing to steer.
    if returns_code == revenue_code:
        return
    steered = False
    for ln in args.lines:
        if ln.credit > 0 and ln.account_code == returns_code:
            ln.account_code = ar_code   # clear the receivable instead
            steered = True
    if steered:
        logger.info(
            "ai-accountant: steered a customer receipt off sales-returns (%s) "
            "to trade debtors (%s).", returns_code, ar_code
        )


# ---------------------------------------------------------------------------
# propose_create_transaction
# ---------------------------------------------------------------------------


class ProposedLine(BaseModel):
    account_code: str = Field(
        ...,
        description="Exact account code from the chart of accounts (e.g. '1110', '6110').",
        min_length=1,
    )
    debit: Money = Field(
        0, ge=0,
        description=(
            "Debit amount in the transaction's currency, written as the user/"
            "document writes it: pounds with their pence (£7.50 is 7.50), whole "
            "rials (no decimals). Never in pence/cents: £300 is 300, not 30000; "
            "never multiply by 100."
        ),
    )
    credit: Money = Field(
        0, ge=0,
        description=(
            "Credit amount in the transaction's currency — same scale as debit "
            "(£7.50 is 7.50; never multiplied by 100)."
        ),
    )
    line_description: str | None = Field(None, max_length=512)

    @model_validator(mode="after")
    def _exactly_one_of_debit_or_credit(self) -> "ProposedLine":
        if (self.debit > 0) == (self.credit > 0):
            raise ValueError(
                "Each line must have exactly one of debit > 0 or credit > 0 (never both, never neither)."
            )
        return self


class ProposedEntityLink(BaseModel):
    entity_id: str = Field(..., description="UUID of an existing entity (use find_entity to resolve names first).")
    role: Literal["client", "supplier", "payee", "bank", "employee"] = Field(
        ..., description="The entity's role on this transaction."
    )


class ProposedNewEntity(BaseModel):
    """A party to CREATE on Confirm and link to the transaction. Use only when
    find_entity found no match and the user clearly named a real party."""
    name: str = Field(..., min_length=2, max_length=80,
                      description="The party's name, e.g. 'Dan Campbell'.")
    type: Literal["client", "supplier", "employee", "bank"] = Field(
        ...,
        description=(
            "client | supplier | employee | bank. Map a contractor / freelancer "
            "/ subcontractor / vendor to 'supplier', and a customer to 'client'."
        ),
    )
    role: Literal["client", "supplier", "payee", "bank", "employee"] | None = Field(
        None, description="Role on this transaction; defaults from type when omitted."
    )
    existing_account_code: str | None = Field(
        None,
        description="For type='bank' ONLY: link to this existing cash account code "
                    "instead of creating a new GL bank account.",
    )


class ProposeCreateTransactionInput(Replaceable):
    date: _date = Field(..., description="Transaction date (ISO YYYY-MM-DD). Defaults to today if unstated.")
    description: str = Field(
        ...,
        description="Human-readable summary, e.g. 'Q2 sales — cash receipt' or 'paid Kim Nguyen — salary'.",
        min_length=1, max_length=1024,
    )
    reference: str | None = Field(
        None,
        description="Optional reference number (invoice #, receipt #, voucher #).",
        max_length=128,
    )
    currency: str | None = Field(
        None,
        description=(
            "ISO currency code (IRR, GBP, USD, EUR…). Use the currency the "
            "user or document stated; otherwise default to the company "
            "reporting currency from get_company_defaults. NEVER relabel a "
            "stated currency (e.g. don't turn GBP into IRR)."
        ),
        min_length=3, max_length=8,
    )
    lines: list[ProposedLine] = Field(
        ...,
        description=(
            "The journal lines. Must be balanced (total debit == total credit) and have "
            "at least two entries (one debit, one credit)."
        ),
        min_length=2,
    )
    entity_links: list[ProposedEntityLink] = Field(
        default_factory=list,
        description="Optional links to EXISTING entities (resolved via find_entity).",
    )
    new_entities: list[ProposedNewEntity] = Field(
        default_factory=list,
        description=(
            "New parties to CREATE on Confirm and link to this entry. Use when "
            "find_entity returned no usable match and the user is clearly naming "
            "a real party (e.g. 'Dan is a contractor', 'new supplier Acme'). The "
            "entity is created only when the user confirms — never silently."
        ),
    )
    attachment_ids: list[str] = Field(
        default_factory=list,
        description=(
            "IDs of document files (invoice/receipt) to attach to this transaction. "
            "When the user attached a document this turn, include its attachment_id "
            "here so the file links to the entry on confirm."
        ),
    )
    bank_statement_row_id: str | None = Field(
        None,
        description=(
            "When this entry posts an 'unrecorded' bank statement row from "
            "review_bank_statement, the row's row_id. On confirm the row is marked as "
            "posted so it is never offered (or posted) again."
        ),
    )

    again: bool = Field(
        False,
        description=(
            "True only when the user, told that the same move between two categories is already in the books, "
            "says to make it again."
        ),
    )

    @model_validator(mode="after")
    def _balanced(self) -> "ProposeCreateTransactionInput":
        total_dr = sum(ln.debit for ln in self.lines)
        total_cr = sum(ln.credit for ln in self.lines)
        if total_dr != total_cr:
            raise ValueError(
                f"Unbalanced: total debit = {total_dr}, total credit = {total_cr}. "
                f"Adjust the line amounts so they balance before proposing."
            )
        if total_dr == 0:
            raise ValueError("Zero-amount transaction — debit and credit totals are both 0.")
        return self


class ProposeCreateTransaction(BaseTool):
    name = "propose_create_transaction"
    category = "proposal"
    description = (
        "Register a pending journal entry. The transaction is NOT written to the ledger "
        "yet — the user must explicitly confirm via the action card in the chat UI. "
        "This tool returns a confirmation_token and a human-readable summary; the "
        "actual write happens when the user clicks Confirm. "
        "\n\n"
        "Always: (1) resolve account_codes from the chart of accounts (call query_ledger "
        "with a code prefix if you're unsure which account fits). "
        "(2) resolve entity names via find_entity before referencing them in "
        "entity_links. (3) ensure the lines balance (total debit == total credit). "
        "(4) ask the user to confirm ambiguous fields (date, currency, account) before "
        "proposing — never guess on writes."
    )
    InputSchema = ProposeCreateTransactionInput

    async def run(self, ctx: ToolContext, args: ProposeCreateTransactionInput) -> dict[str, Any]:
        # Amount sanity guard (financial safety): a wrong amount a user might
        # one-click confirm is the worst failure. Reject impossible magnitudes
        # outright, and cross-check the proposed total against the amounts in
        # the source (OCR'd document total / numbers in the user's message, or
        # the bank statement row the card settles — checked below).
        total = sum(ln.debit for ln in args.lines)
        _guard_one_person_per_card(ctx, args)
        if not args.bank_statement_row_id:
            _guard_amount(ctx, total)
            _guard_toman(ctx, total)
            _guard_typed_over_document(ctx, total)
            _guard_one_card_per_receipt(ctx, total)
            _guard_seed_accounts(ctx, args.lines)
            _guard_stated_currency(ctx, args)
            _guard_people_direction(ctx, args)
            _guard_place_currency(ctx, args)
            _guard_money_back(ctx, args)
            _guard_place_below_zero(ctx, args)
            _guard_own_transfer(ctx, args)
            _guard_move_made_already(ctx, args)

        # Anchor the entry date to reality. The model is unreliable at "today"
        # (it dated a "…today" expense 2023-10-18 and mid-session copied an
        # earlier invoice's date), so resolve relative/missing dates from the
        # server's clock. OCR/document turns keep the document's own date.
        from app.models.entity import Entity as _Entity
        banks = tuple(n for (n,) in ctx.db.execute(select(_Entity.name).where(_Entity.type == "bank")).all())
        scheduled = _mentions_scheduled(ctx.user_message, banks)
        today = book_today(ctx.db)  # the book's local day, not the server's UTC one (#13)
        statement_row = None
        if args.bank_statement_row_id:
            # Posting a bank-statement row: the bank's date is the truth — not
            # the model's guess, and not "today" from the relative-date resolver
            # (the user's message is just "next" or "post it").
            from app.models.bank_statement import BankStatementRow

            try:
                statement_row = ctx.db.get(BankStatementRow, uuid.UUID(str(args.bank_statement_row_id)))
            except (ValueError, TypeError):
                statement_row = None
            if statement_row is None:
                raise ToolError(
                    f"Bank statement row {args.bank_statement_row_id!r} not found — call "
                    f"review_bank_statement again and use a row_id from its findings.",
                    code="statement_row_not_found",
                )
            if statement_row.created_transaction_id is not None:
                raise ToolError(
                    "That bank statement row is already posted to the books — do not propose it again. "
                    "Call review_bank_statement for the current findings and take the next one.",
                    code="statement_row_already_posted",
                )
            if statement_row.recon_status == "duplicate":
                raise ToolError(
                    "That bank statement row is a duplicate of one already imported — it must not be posted.",
                    code="statement_row_duplicate",
                )
            _guard_amount(ctx, total, record_amount=(statement_row.debit or 0) or (statement_row.credit or 0))
            args.date = statement_row.tx_date
            # …and so is the bank's narration: weaker models paraphrase or
            # garble Persian text when copying it into the proposal.
            if _usable_narration(statement_row.description):
                args.description = statement_row.description.strip()[:1024]
            # …and so is the bank account: the statement's own, not the chart's generic one.
            _anchor_bank_leg(ctx.db, statement_row, args.lines)
        else:
            args.date = resolve_entry_date(
                ctx.user_message, args.date, today=today,
                has_attachment=bool(getattr(ctx, "attachment_ids", None)),
                scheduled=scheduled,
                earlier=_earlier_user_messages(ctx),
                replaced_date=_replaced_card_date(ctx, getattr(args, "replaces", None), self.name),
            )

        # Future-date guard, enforced server-side against the REAL today (the
        # model judged "future" against its training-era clock and wrongly
        # refused valid past dates). A past/today date always records; reject
        # only a date >1 day ahead that the user didn't say is scheduled.
        if args.date > today + timedelta(days=1) and not scheduled:
            raise ToolError(
                f"{args.date.isoformat()} is in the future. I can only record past or "
                f"present dates unless you say it's scheduled (e.g. 'schedule it for …').",
                code="future_date",
            )

        # Block proposing into a closed (locked) period.
        from app.services.period_service import get_closed_period
        locked_through = get_closed_period(ctx.db)
        if locked_through is not None and args.date <= locked_through:
            raise ToolError(
                f"The books are closed through {locked_through.isoformat()}, so I can't "
                f"record an entry dated {args.date.isoformat()}. Ask an admin to reopen "
                f"the period, or use a later date.",
                code="period_locked",
            )

        # Direction / account guards run BEFORE validation so any corrected
        # account code is validated and included in the summary lookup.
        #  - a payment ("I paid …") must CREDIT cash, never debit it; flip a
        #    wholesale-reversed entry (the supplier-payment bug).
        #  - a customer receipt must clear trade debtors, not sales returns.
        _guard_direction(ctx, args)
        _guard_receipt_account(ctx, args)

        # Resolve and validate every account code referenced in the lines. A code from
        # the user's own books (1302) is the account it became (613102, scenario AH7).
        from app.services.account_resolver import account_by_source_code
        for ln in args.lines:
            became = account_by_source_code(ctx.db, ln.account_code)
            if became is not None:
                ln.account_code = became.code
        codes = [ln.account_code for ln in args.lines]
        existing = ctx.db.execute(
            select(Account).where(Account.code.in_(codes))
        ).scalars().all()
        found: dict[str, Account] = {a.code: a for a in existing}
        missing = [c for c in codes if c not in found]
        if missing:
            raise ToolError(
                f"Account code(s) not found in chart of accounts: {missing}. "
                f"Call query_ledger or get_account_balance to discover the right code.",
                code="account_not_found",
            )

        # Resolve entity links.
        if args.entity_links:
            entity_ids = [link.entity_id for link in args.entity_links]
            try:
                entity_uuids = [uuid.UUID(eid) for eid in entity_ids]
            except (TypeError, ValueError) as e:
                raise ToolError(
                    f"entity_id must be a UUID returned by find_entity: {e}",
                    code="invalid_entity_id",
                ) from e
            ents = ctx.db.execute(
                select(Entity).where(Entity.id.in_(entity_uuids))
            ).scalars().all()
            found_eids = {str(e.id) for e in ents}
            missing_eids = [eid for eid in entity_ids if eid not in found_eids]
            if missing_eids:
                raise ToolError(
                    f"Entity ID(s) not found: {missing_eids}. Call find_entity to "
                    f"discover the right ID.",
                    code="entity_not_found",
                )

        # Validate and preview any new entities to be created on Confirm. The
        # type is decided DETERMINISTICALLY (a freelancer/contractor is a
        # supplier, not an employee), overriding the model's non-deterministic
        # pick, using the message + description + whether the entry debits a
        # staff-cost account.
        debit_codes = [ln.account_code for ln in args.lines if ln.debit > 0]
        staff_cost = any_staff_cost(ctx.db, debit_codes) if debit_codes else None
        classify_text = f"{ctx.user_message or ''} {args.description or ''}"
        new_entity_previews: list[dict[str, Any]] = []
        for ne in args.new_entities:
            try:
                clean = _validate_name(ne.name)
            except EntityCreateError as e:
                raise ToolError(str(e), code="invalid_entity_name") from e
            etype = classify_entity_type(ne.type, text=classify_text, staff_cost=staff_cost)
            preview = {
                "name": clean, "type": etype,
                "role": (ne.role or _default_role_for_type(etype)),
            }
            if etype == "bank":
                # Preview the GL cash account the bank will use (existing or the
                # next free code) — created for real only on Confirm.
                if ne.existing_account_code and ctx.db.execute(
                    select(Account.id).where(Account.code == ne.existing_account_code.strip())
                ).first():
                    preview["account_code"] = ne.existing_account_code.strip()
                    preview["account_existing"] = True
                else:
                    # the code confirm will give it: beside the chart's banks (111002), else the locale's range
                    from app.services.ai_accountant.entity_create import predicted_bank_account_code
                    preview["account_code"] = predicted_bank_account_code(ctx.db)
                    preview["account_existing"] = False
            new_entity_previews.append(preview)

        # Persist the proposal. tool_input is the validated dict; we
        # serialise dates as ISO strings so JSON storage round-trips
        # losslessly.
        token = uuid.uuid4()
        payload = args.model_dump(mode="json")  # dates → ISO strings
        # Persist the deterministically-classified types (and the resolved role)
        # so Confirm creates each party with the corrected type, not the model's.
        for i, prev in enumerate(new_entity_previews):
            if i < len(payload.get("new_entities", [])):
                payload["new_entities"][i]["type"] = prev["type"]
                payload["new_entities"][i]["role"] = prev["role"]

        # Always link any attachments uploaded with this chat turn, merging
        # them with whatever the model put in attachment_ids. This makes the
        # file follow the entry even if a weaker model forgets to echo the
        # UUID into the proposal (chat-attachment feature).
        # …but a card the model gave one of the turn's files is that file's: two receipts, two cards, each with its
        # own receipt (chat review 2026-11-10, scenario CB1)
        named = [a for a in payload.get("attachment_ids", []) if a in (ctx.attachment_ids or [])]
        merged_attachments = named if named and len(ctx.attachment_ids or []) > 1 else list(
            dict.fromkeys([*payload.get("attachment_ids", []), *(ctx.attachment_ids or [])])
        )
        payload["attachment_ids"] = merged_attachments

        proposal = AIProposal(
            confirmation_token=token,
            user_id=ctx.user_id,
            session_id=ctx.chat_session_id,
            tool_name=self.name,
            tool_input=payload,
            user_message=ctx.user_message,
            status="pending",
        )
        ctx.db.add(proposal)
        ctx.db.commit()
        ctx.db.refresh(proposal)

        # Build the human-readable summary Claude will surface to the user.
        total = sum(ln.debit for ln in args.lines)
        summary_lines = []
        for ln in args.lines:
            acc = found[ln.account_code]
            if ln.debit:
                summary_lines.append(f"  DR {ln.account_code} {acc.name}: {grouped(ln.debit)}")
            else:
                summary_lines.append(f"  CR {ln.account_code} {acc.name}: {grouped(ln.credit)}")
        summary = (
            f"Proposed journal entry on {args.date.isoformat()} ({args.currency}):\n"
            f"  {args.description}\n"
            + "\n".join(summary_lines)
            + f"\n  Total: {grouped(total)} {args.currency}"
        )
        for p in new_entity_previews:
            if p["type"] == "bank" and p.get("account_code"):
                verb = "use" if p.get("account_existing") else "new"
                summary += f"\n  Will create bank: {p['name']} → {verb} cash account {p['account_code']}"
            else:
                summary += f"\n  Will create {p['type']}: {p['name']}"

        # Whether the card needs approval, and its "needs approval" line, come
        # from ``guardrails.review`` — the same check Confirm runs — which the
        # orchestrator applies to every proposal (review 2026-11-28, CV1). This
        # tool used to read the expense limit on its own, so its card could say
        # "needs approval" while Confirm posted.
        expires_at = (datetime.now(timezone.utc) + PROPOSAL_TTL).isoformat()
        between = _between_you_and(ctx, args)
        return {
            "confirmation_token": str(token),
            "status": "pending",
            "needs_approval": False,
            "new_entities": new_entity_previews,
            "expires_at": expires_at,
            "summary": summary,
            "tool_name": self.name,
            "preview": payload,
            # what is owed between the user and the person, now and once this card is posted: «حساب من با امیر
            # الان چقدر هست؟» got the 300 of now, never the 900 (scenario BC1)
            **({"between_you_and": between} if between else {}),
            "next_steps": (
                "Show this proposal to the user as an action card. They must click "
                "Confirm in the UI to commit it; clicking Cancel discards it. The "
                "card is rendered automatically by the chat UI — do not re-paste the "
                "summary verbatim, just briefly explain what you proposed."
            ),
        }


# ---------------------------------------------------------------------------
# propose_create_entity (standalone master-data create)
# ---------------------------------------------------------------------------


def _default_role_for_type(etype: str) -> str:
    return {"client": "client", "supplier": "supplier", "employee": "employee",
            "bank": "bank", "shareholder": "shareholder"}.get(etype, "supplier")


class ProposeCreateEntityInput(BaseModel):
    name: str = Field(..., min_length=2, max_length=80,
                      description="The party's name, e.g. 'Acme Ltd' or 'Dan Campbell'.")
    type: Literal["client", "supplier", "employee", "bank", "shareholder"] = Field(
        ...,
        description=(
            "client | supplier | employee | bank | shareholder. Map contractor / "
            "freelancer / subcontractor / vendor → 'supplier'; customer → 'client'; "
            "partner / founder / investor / سهامدار → 'shareholder' (NEVER "
            "'employee' — equity holders follow different accounting)."
        ),
    )
    existing_account_code: str | None = Field(
        None,
        description="For type='bank' ONLY: link to this existing cash account code "
                    "instead of creating a new GL bank account.",
    )
    # Contact details — fold whatever the user gave into this ONE confirm card.
    phone: str | None = Field(None, max_length=64)
    email: str | None = Field(None, max_length=256)
    address: str | None = Field(None, max_length=512)
    tax_id: str | None = Field(None, max_length=128)
    economic_code: str | None = Field(None, max_length=32, description="شماره اقتصادی")
    contact_person: str | None = Field(None, max_length=256)
    # The party's OWN bank account — essential for employees (payroll pays them
    # there); useful for suppliers.
    bank_name: str | None = Field(None, max_length=128)
    account_holder: str | None = Field(None, max_length=256)
    account_number: str | None = Field(None, max_length=64)
    iban: str | None = Field(None, max_length=34, description="IBAN / شماره شبا")
    sort_code: str | None = Field(None, max_length=16)


def _refuse_bad_ir_ids(db, economic_code: str | None) -> None:
    """An Iranian party's economic code is checked before the card is shown,
    as the Parties page does (issue #3); confirming re-checks it."""
    from fastapi import HTTPException

    from app.api.entities import check_ir_ids
    try:
        check_ir_ids(db, None, economic_code)
    except HTTPException as e:
        raise ToolError(str(e.detail), code="invalid_economic_code") from e


class ProposeCreateEntity(BaseTool):
    name = "propose_create_entity"
    category = "proposal"
    description = (
        "Register a pending NEW ENTITY (client / supplier / employee / bank) for "
        "the user to confirm. Creating an entity is a master-data write, so it is "
        "NOT saved until the user clicks Confirm on the action card. Use this when "
        "find_entity found no match and the user is onboarding a real party with no "
        "transaction (e.g. 'add Acme Ltd as a client'). To create a party AND record "
        "a payment in one step, use propose_create_transaction's new_entities field "
        "instead. For type='bank', a GL cash account is created (or linked) so the "
        "bank can immediately be used as a payment source."
    )
    InputSchema = ProposeCreateEntityInput

    async def run(self, ctx: ToolContext, args: ProposeCreateEntityInput) -> dict[str, Any]:
        try:
            clean = _validate_name(args.name)
        except EntityCreateError as e:
            raise ToolError(str(e), code="invalid_entity_name") from e
        _refuse_bad_ir_ids(ctx.db, args.economic_code)
        # Deterministic type: a freelancer/contractor named in the message is a
        # supplier even if the model said "employee".
        etype = classify_entity_type(args.type, text=(ctx.user_message or ""))

        # Duplicate guard: a create for a party that already exists (matched
        # case/whitespace/Persian-letterform-insensitively) becomes an UPDATE of
        # that record — never a duplicate. Worst case is a bank: a second
        # 'آینده جردن' would also mint a second GL cash account.
        from app.services.ai_accountant.entity_create import find_entity_normalized
        existing = find_entity_normalized(ctx.db, etype, clean)
        if existing is not None:
            details = {}
            for f in ("phone", "email", "address", "tax_id", "economic_code",
                      "contact_person", "bank_name", "account_holder",
                      "account_number", "iban", "sort_code"):
                v = getattr(args, f, None)
                if v is not None and str(v).strip():
                    details[f] = str(v).strip()
            if not details:
                raise ToolError(
                    f"A {etype} named {existing.name!r} already exists "
                    f"(entity_id {existing.id}). Do not create a duplicate — ask "
                    "the user whether they meant to update the existing record, "
                    "then use propose_update_entity with this entity_id.",
                    code="entity_exists",
                )
            token = uuid.uuid4()
            payload = {"entity_id": str(existing.id), "new_name": None,
                       "new_type": None, "details": details,
                       "old_name": existing.name, "old_type": existing.type}
            proposal = AIProposal(
                confirmation_token=token, user_id=ctx.user_id,
                session_id=ctx.chat_session_id, tool_name="propose_update_entity",
                tool_input=payload, user_message=ctx.user_message, status="pending",
            )
            ctx.db.add(proposal)
            ctx.db.commit()
            ctx.db.refresh(proposal)
            shown = [f"{k.replace('_', ' ')}: {v}" for k, v in details.items()]
            summary = (f"Will update existing {existing.type} '{existing.name}' · "
                       + " · ".join(shown[:6]))
            return {
                "confirmation_token": str(token),
                "status": "pending",
                "expires_at": (datetime.now(timezone.utc) + PROPOSAL_TTL).isoformat(),
                "summary": summary,
                "tool_name": "propose_update_entity",
                "preview": payload,
                "next_steps": (
                    f"A {existing.type} named '{existing.name}' already exists, so "
                    "this was converted to an UPDATE of that record (no duplicate, "
                    "no new account). Show the card; the details are saved onto the "
                    "existing entity when the user clicks Confirm."
                ),
            }

        preview: dict[str, Any] = {"name": clean, "type": etype,
                                   "role": _default_role_for_type(etype)}
        summary = f"Proposed new {etype}: {clean}"
        if etype == "bank":
            if args.existing_account_code and ctx.db.execute(
                select(Account.id).where(Account.code == args.existing_account_code.strip())
            ).first():
                preview["account_code"] = args.existing_account_code.strip()
                preview["account_existing"] = True
                summary = f"Proposed new bank: {clean} → use cash account {preview['account_code']}"
            else:
                from app.services.ai_accountant.entity_create import predicted_bank_account_code
                preview["account_code"] = predicted_bank_account_code(ctx.db)
                preview["account_existing"] = False
                if preview["account_code"]:
                    summary = f"Proposed new bank: {clean} → new cash account {preview['account_code']}"

        # Fold provided contact + bank details into the ONE card. Missing key
        # details are noted in the summary but NEVER block creation.
        _DETAIL_FIELDS = ("phone", "email", "address", "tax_id", "economic_code",
                          "contact_person", "bank_name", "account_holder",
                          "account_number", "iban", "sort_code")
        details = {}
        for f in _DETAIL_FIELDS:
            v = getattr(args, f, None)
            if v is not None and str(v).strip():
                details[f] = str(v).strip()
        if details:
            preview["details"] = details
            shown = [f"{k.replace('_', ' ')}: {v}" for k, v in details.items()]
            summary += " · " + " · ".join(shown[:6])
        missing = []
        if etype in ("client", "supplier") and "phone" not in details and "address" not in details:
            missing.append("phone/address")
        if etype == "employee" and not any(k in details for k in ("iban", "account_number")):
            missing.append("bank account (needed for payroll)")
        if missing:
            summary += " — missing: " + ", ".join(missing)

        token = uuid.uuid4()
        payload = {"name": clean, "type": etype,
                   "existing_account_code": args.existing_account_code,
                   "details": details}
        proposal = AIProposal(
            confirmation_token=token, user_id=ctx.user_id,
            session_id=ctx.chat_session_id, tool_name=self.name,
            tool_input=payload, user_message=ctx.user_message, status="pending",
        )
        ctx.db.add(proposal)
        ctx.db.commit()
        ctx.db.refresh(proposal)

        expires_at = (datetime.now(timezone.utc) + PROPOSAL_TTL).isoformat()
        return {
            "confirmation_token": str(token),
            "status": "pending",
            "new_entities": [preview],
            "expires_at": expires_at,
            "summary": summary,
            "tool_name": self.name,
            "preview": payload,
            "next_steps": (
                "Show this as an action card. The entity is created only when the "
                "user clicks Confirm. Briefly say what you proposed and end your turn."
            ),
        }


# ---------------------------------------------------------------------------
# propose_update_entity (rename / retype an EXISTING party)
# ---------------------------------------------------------------------------


# Contact + bank fields an update may fill in (mirrors ProposeCreateEntityInput).
_UPDATE_DETAIL_FIELDS = ("phone", "email", "address", "tax_id", "economic_code",
                         "contact_person", "bank_name", "account_holder",
                         "account_number", "iban", "sort_code")


class ProposeUpdateEntityInput(BaseModel):
    entity_id: str | None = Field(
        None, description="The entity's id (from find_entity / list_entities). Preferred.")
    current_name: str | None = Field(
        None, min_length=2, max_length=120,
        description="Exact current name, used to look the entity up when no id is given.")
    new_name: str | None = Field(
        None, min_length=2, max_length=80, description="The new name, when renaming.")
    new_type: Literal["client", "supplier", "employee", "bank", "shareholder"] | None = Field(
        None, description="The corrected type, when re-classifying (e.g. employee → shareholder).")
    # Fill in missing contact/bank details on the SAME record (e.g. completing
    # an imported entity: IBAN, address, phone, …).
    phone: str | None = Field(None, max_length=64)
    email: str | None = Field(None, max_length=256)
    address: str | None = Field(None, max_length=512)
    tax_id: str | None = Field(None, max_length=128)
    economic_code: str | None = Field(None, max_length=32, description="شماره اقتصادی")
    contact_person: str | None = Field(None, max_length=256)
    bank_name: str | None = Field(None, max_length=128)
    account_holder: str | None = Field(None, max_length=256)
    account_number: str | None = Field(None, max_length=64)
    iban: str | None = Field(None, max_length=34, description="IBAN / شماره شبا")
    sort_code: str | None = Field(None, max_length=16)

    def detail_updates(self) -> dict[str, str]:
        out = {}
        for f in _UPDATE_DETAIL_FIELDS:
            v = getattr(self, f, None)
            if v is not None and str(v).strip():
                out[f] = str(v).strip()
        return out

    @model_validator(mode="after")
    def _check(self):
        if not self.entity_id and not self.current_name:
            raise ValueError("Give entity_id or current_name to identify the entity.")
        if self.new_name is None and self.new_type is None and not self.detail_updates():
            raise ValueError(
                "Nothing to change — give new_name, new_type, and/or detail fields "
                "(iban, address, phone, …).")
        return self


class ProposeUpdateEntity(BaseTool):
    name = "propose_update_entity"
    category = "proposal"
    description = (
        "Update an EXISTING entity (client / supplier / employee / bank / "
        "shareholder), pending the user's confirmation: rename it, correct its "
        "type, and/or fill in missing contact + bank details (iban, address, "
        "phone, account_number, …). USE THIS — never propose_create_entity — "
        "when the party already exists, including completing an imported record "
        "('update entity <id>', 'add the IBAN for…'). Look the entity up first "
        "with find_entity (or use the id the user gave), then pass entity_id here."
    )
    InputSchema = ProposeUpdateEntityInput

    async def run(self, ctx: ToolContext, args: ProposeUpdateEntityInput) -> dict[str, Any]:
        from app.models.entity import Entity

        _refuse_bad_ir_ids(ctx.db, args.economic_code)
        entity = None
        if args.entity_id:
            try:
                entity = ctx.db.get(Entity, uuid.UUID(str(args.entity_id)))
            except (ValueError, TypeError):
                entity = None
        if entity is None and args.current_name:
            matches = ctx.db.execute(
                select(Entity).where(Entity.name.ilike(args.current_name.strip()))
            ).scalars().all()
            if len(matches) == 1:
                entity = matches[0]
            elif len(matches) > 1:
                raise ToolError(
                    f"Multiple entities are named {args.current_name!r} — use "
                    "find_entity and pass the exact entity_id.",
                    code="ambiguous_entity",
                )
        if entity is None:
            raise ToolError(
                "Entity not found. Use find_entity to locate it, then pass its "
                "entity_id.", code="entity_not_found",
            )

        new_name = None
        if args.new_name is not None:
            try:
                new_name = _validate_name(args.new_name)
            except EntityCreateError as e:
                raise ToolError(str(e), code="invalid_entity_name") from e

        details = args.detail_updates()
        changes = []
        if new_name and new_name != entity.name:
            changes.append(f"rename '{entity.name}' → '{new_name}'")
        if args.new_type and args.new_type != entity.type:
            changes.append(f"type {entity.type} → {args.new_type}")
        for f, v in details.items():
            changes.append(f"set {f.replace('_', ' ')}: {v}")
        if not changes:
            raise ToolError("The entity already matches the requested values — nothing to change.",
                            code="no_change")

        token = uuid.uuid4()
        payload = {"entity_id": str(entity.id), "new_name": new_name,
                   "new_type": args.new_type, "details": details,
                   "old_name": entity.name, "old_type": entity.type}
        proposal = AIProposal(
            confirmation_token=token, user_id=ctx.user_id,
            session_id=ctx.chat_session_id, tool_name=self.name,
            tool_input=payload, user_message=ctx.user_message, status="pending",
        )
        ctx.db.add(proposal)
        ctx.db.commit()
        ctx.db.refresh(proposal)

        summary = f"Proposed update to {entity.name}: " + "; ".join(changes)
        expires_at = (datetime.now(timezone.utc) + PROPOSAL_TTL).isoformat()
        return {
            "confirmation_token": str(token),
            "status": "pending",
            "expires_at": expires_at,
            "summary": summary,
            "tool_name": self.name,
            "preview": payload,
            "next_steps": (
                "Show this as an action card. The change applies only when the "
                "user clicks Confirm. Briefly say what will change and end your turn."
            ),
        }


# ---------------------------------------------------------------------------
# Registry helper
# ---------------------------------------------------------------------------


def register_proposal_tools(registry) -> None:
    registry.register(ProposeCreateTransaction())
    registry.register(ProposeCreateEntity())
    registry.register(ProposeUpdateEntity())
    registry.register(ProposeReverseTransaction())


# ---------------------------------------------------------------------------
# propose_reverse_transaction (undo/reverse an EXISTING journal entry).
# Defined after register_proposal_tools on purpose (name resolution happens at
# call time); registered above.
# ---------------------------------------------------------------------------


# the user asking for the opening entry itself
_OPENING_NAMED = re.compile(r"افتتاحیه|افتتاح|opening|apertura|افتتاحي", re.IGNORECASE)


class ProposeReverseTransactionInput(BaseModel):
    transaction_id: str | None = Field(
        None, description="The transaction's id, when known (e.g. from query_ledger).")
    reference: str | None = Field(
        None, max_length=128, description="…or its reference (e.g. 'REC-NET-2026-08-01').")
    last: bool = Field(
        False, description="…or true to reverse the MOST RECENT recorded entry.")

    @model_validator(mode="after")
    def _check(self):
        if not self.transaction_id and not self.reference and not self.last:
            raise ValueError("Give transaction_id, reference, or last=true.")
        return self


class ProposeReverseTransaction(BaseTool):
    name = "propose_reverse_transaction"
    category = "proposal"
    description = (
        "Reverse (undo) an EXISTING recorded journal entry, pending the user's "
        "confirmation. The reversal's legs are computed SERVER-SIDE by mirroring "
        "the original's lines exactly — ALWAYS use this for 'undo/reverse the "
        "last transaction' or 'برگردون/معکوس کن' requests; NEVER hand-build a "
        "reversal with propose_create_transaction (a wrong-direction reversal "
        "double-books instead of undoing)."
    )
    InputSchema = ProposeReverseTransactionInput

    async def run(self, ctx: ToolContext, args: ProposeReverseTransactionInput) -> dict[str, Any]:
        from datetime import date as _date

        from app.models.transaction import Transaction, TransactionLine

        txn = None
        if args.transaction_id:
            try:
                txn = ctx.db.get(Transaction, uuid.UUID(str(args.transaction_id)))
            except (ValueError, TypeError):
                txn = None
            if txn is not None and txn.deleted_at is not None:
                txn = None
        if txn is None and args.reference:
            txn = ctx.db.execute(
                select(Transaction).where(
                    Transaction.reference == args.reference.strip(),
                    Transaction.deleted_at.is_(None),
                ).order_by(Transaction.created_at.desc())
            ).scalars().first()
        if txn is None and args.last:
            txn = ctx.db.execute(
                select(Transaction).where(Transaction.deleted_at.is_(None))
                .order_by(Transaction.created_at.desc()).limit(1)
            ).scalars().first()
        if txn is None:
            raise ToolError(
                "Transaction to reverse not found — give its id or reference, or "
                "last=true for the most recent entry.", code="transaction_not_found")
        from app.services.chart_service import is_opening_entry
        if is_opening_entry(txn) and not _OPENING_NAMED.search(ctx.user_message or ""):
            # every account's opening balance is on it: it goes only when the user asks for the opening itself
            # (chat review 2026-11-10, scenario BU2)
            raise ToolError(
                "That is the opening balances entry — every account's opening balance is on it. Don't reverse it "
                "unless the user asks for the opening entry by name; tell them what it holds instead.",
                code="opening_journal")

        rev_ref = f"REV-{(txn.reference or str(txn.id)[:8])}"[:128]
        already = ctx.db.execute(
            select(Transaction.id).where(
                Transaction.reference == rev_ref, Transaction.deleted_at.is_(None))
        ).first()
        if already:
            raise ToolError(
                f"That entry was already reversed ({rev_ref}). Reversing again "
                "would double-book — tell the user instead.", code="already_reversed")

        lines = ctx.db.execute(
            select(TransactionLine).where(TransactionLine.transaction_id == txn.id)
        ).scalars().all()
        if not lines:
            raise ToolError("The transaction has no lines to reverse.", code="empty_transaction")
        mirrored = []
        for ln in lines:
            acc = ctx.db.get(Account, ln.account_id)
            if acc is None:
                raise ToolError("A line's account is not accessible — cannot build "
                                "the reversal safely.", code="account_missing")
            mirrored.append({
                "account_code": acc.code,
                "debit": ln.credit,    # exact mirror — never model-authored
                "credit": ln.debit,
                "line_description": f"Reversal: {ln.line_description or txn.description or ''}"[:512],
            })

        payload = {
            "date": book_today(ctx.db).isoformat(),
            "reference": rev_ref,
            "description": f"Reversal of {txn.reference or str(txn.id)[:8]} — {(txn.description or '')}"[:2000],
            "currency": txn.currency or "IRR",
            "lines": mirrored,
            "entity_links": [
                {"entity_id": str(link.entity_id), "role": link.role}
                for link in (txn.entity_links or [])
            ],
        }
        token = uuid.uuid4()
        proposal = AIProposal(
            confirmation_token=token, user_id=ctx.user_id,
            session_id=ctx.chat_session_id, tool_name="propose_create_transaction",
            tool_input=payload, user_message=ctx.user_message, status="pending",
        )
        ctx.db.add(proposal)
        ctx.db.commit()
        ctx.db.refresh(proposal)

        total = sum(m["debit"] for m in mirrored)
        summary = (
            f"Reversal of {txn.reference or str(txn.id)[:8]} ({txn.date}): "
            + "; ".join(f"{'DR' if m['debit'] else 'CR'} {m['account_code']} "
                        f"{grouped((m['debit'] or m['credit']))}" for m in mirrored[:4])
            + f" · Total {grouped(total)} {txn.currency or 'IRR'}"
        )
        return {
            "confirmation_token": str(token),
            "status": "pending",
            "expires_at": (datetime.now(timezone.utc) + PROPOSAL_TTL).isoformat(),
            "summary": summary,
            "tool_name": "propose_create_transaction",
            "preview": payload,
            "next_steps": (
                "Show this as an action card — the legs are the exact mirror of the "
                "original entry. It posts only when the user clicks Confirm."
            ),
        }
