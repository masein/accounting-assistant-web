"""Foreign exchange service: manages reporting currency and rate lookup/conversion.

Conventions:
  - `rate` on an ExchangeRate row means: 1 unit of `from_currency`
    equals `rate` units of `to_currency` on `effective_date`.
  - For a conversion on some query date `d`, we pick the most recent
    rate with effective_date <= d. If none exists, we fall back to
    the earliest available rate; if still nothing, we return None.
  - If `from == to`, the rate is always 1.0 (identity).
  - Inverse lookups are supported: if no direct rate is stored but
    the reverse pair has one, we invert it.
  - A company's own rates for a pair (either direction) replace the shared
    ones for that pair; another company's rates are never seen.
  - A pair with no rate either way is crossed through USD, EUR, GBP or IRR
    when both legs are known.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date
from typing import Iterable

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting
from app.models.exchange_rate import ExchangeRate

logger = logging.getLogger(__name__)

REPORTING_CURRENCY_KEY = "reporting_currency"
DEFAULT_REPORTING_CURRENCY = "IRR"


def get_reporting_currency(db: Session) -> str:
    return configured_base_currency(db) or DEFAULT_REPORTING_CURRENCY


def configured_base_currency(db: Session) -> str | None:
    """The base currency the book has set — the tenant company's own, else the
    reporting-currency setting — or None when neither is set."""
    # In a tenant-scoped request the company's own base currency wins.
    from app.db.tenant import get_current_company
    cid = get_current_company()
    if cid:
        import uuid
        from app.models.company import Company
        try:
            cid = uuid.UUID(str(cid))  # the ContextVar holds a str; the PK is UUID
        except (ValueError, TypeError):
            cid = None
        company = db.get(Company, cid) if cid else None
        if company and (company.base_currency or "").strip():
            return company.base_currency.strip()
    row = db.execute(
        select(AppSetting).where(AppSetting.key == REPORTING_CURRENCY_KEY)
    ).scalar_one_or_none()
    if row and (row.value or "").strip():
        return row.value.strip()
    return None


def _current_company_row(db: Session):
    """The tenant Company row for the active request context, or None."""
    from app.db.tenant import get_current_company
    cid = get_current_company()
    if not cid:
        return None
    import uuid
    from app.models.company import Company
    try:
        return db.get(Company, uuid.UUID(str(cid)))
    except (ValueError, TypeError):
        return None


def set_reporting_currency(db: Session, currency: str) -> str:
    currency = (currency or "").strip().upper() or DEFAULT_REPORTING_CURRENCY
    before = get_reporting_currency(db).strip().upper()
    # The read path prefers the tenant company's base_currency, so the write
    # must update it too — otherwise the saved value is shadowed and the UI
    # "resets" on refresh.
    company = _current_company_row(db)
    if company is not None:
        company.base_currency = currency
    row = db.execute(
        select(AppSetting).where(AppSetting.key == REPORTING_CURRENCY_KEY)
    ).scalar_one_or_none()
    if row:
        row.value = currency
    else:
        db.add(AppSetting(key=REPORTING_CURRENCY_KEY, value=currency))
    db.flush()
    if currency != before:
        # every entry's base amounts were in the old base currency
        from app.services.fx_base import recompute_all
        recompute_all(db)
    return currency


def _viewer() -> uuid.UUID | None:
    """The company whose own rates count alongside the shared ones (None
    outside a company: the scheduler, the CLI)."""
    from app.db.tenant import get_current_company
    cid = get_current_company()
    try:
        return uuid.UUID(str(cid)) if cid else None
    except (ValueError, TypeError):
        return None


def _owned_by(owner):
    return ExchangeRate.company_id.is_(None) if owner is None else ExchangeRate.company_id == owner


def visible_rates():
    """WHERE clause for the rows the current company may see: its own and the
    shared ones — never another company's."""
    owner = _viewer()
    if owner is None:
        return ExchangeRate.company_id.is_(None)
    return or_(ExchangeRate.company_id.is_(None), ExchangeRate.company_id == owner)


def _latest_rate(
    db: Session, from_ccy: str, to_ccy: str, on: date, owner=None, strict: bool = False
) -> ExchangeRate | None:
    """The newest rate on or before ``on`` among ``owner``'s rows (None = the
    shared rows), else — unless ``strict`` — that owner's earliest rate for
    the pair."""
    q = (
        select(ExchangeRate)
        .where(ExchangeRate.from_currency == from_ccy)
        .where(ExchangeRate.to_currency == to_ccy)
        .where(_owned_by(owner))
        .where(ExchangeRate.effective_date <= on)
        .order_by(ExchangeRate.effective_date.desc())
        .limit(1)
    )
    row = db.execute(q).scalar_one_or_none()
    if row or strict:
        return row
    # Fall back to earliest-ever rate for this pair
    fallback = (
        select(ExchangeRate)
        .where(ExchangeRate.from_currency == from_ccy)
        .where(ExchangeRate.to_currency == to_ccy)
        .where(_owned_by(owner))
        .order_by(ExchangeRate.effective_date.asc())
        .limit(1)
    )
    return db.execute(fallback).scalar_one_or_none()


# A pair with no rate either way is priced through one of these, when both
# legs are known: the daily feeds store gold and sterling in rials and the
# dollar against sterling, and GOLDG → GBP or USD → IRR should still work.
CROSS_VIA = ("USD", "EUR", "GBP", "IRR")


def _pair_rate(db: Session, fc: str, tc: str, on: date, strict: bool = False) -> float | None:
    """The pair or its inverse — the company's own rates first: a company that
    has priced a pair itself never gets the shared rate for it."""
    viewer = _viewer()
    for owner in ([viewer, None] if viewer else [None]):
        direct = _latest_rate(db, fc, tc, on, owner, strict)
        if direct:
            return float(direct.rate)
        reverse = _latest_rate(db, tc, fc, on, owner, strict)
        if reverse and reverse.rate:
            return 1.0 / float(reverse.rate)
    return None


def _has_any_rate(db: Session, ccy: str) -> bool:
    q = (select(ExchangeRate.id)
         .where(or_(ExchangeRate.from_currency == ccy, ExchangeRate.to_currency == ccy))
         .where(visible_rates()).limit(1))
    return db.execute(q).first() is not None


def get_rate(
    db: Session, from_ccy: str, to_ccy: str, on: date | None = None, *, strict: bool = False
) -> float | None:
    """Return rate such that amount_in_from * rate == amount_in_to.

    Returns None if no rate is found and currencies differ. ``strict``: only a
    rate dated on or before ``on`` — what an entry is converted at, since its
    rate is then fixed (a rate from months later would stay wrong).
    """
    if (from_ccy or "").strip().upper() == (to_ccy or "").strip().upper():
        return 1.0
    if on is None:
        on = date.today()
    fc = from_ccy.strip().upper()
    tc = to_ccy.strip().upper()
    # A currency in no rate at all can't be reached directly, inversely or
    # through a cross: one query instead of the ~30 the search below makes
    # (every entry posted in such a currency asks — roadmap §4.6).
    if not _has_any_rate(db, fc) or not _has_any_rate(db, tc):
        return None
    rate = _pair_rate(db, fc, tc, on, strict)
    if rate is not None:
        return rate
    for via in CROSS_VIA:
        if via in (fc, tc):
            continue
        first = _pair_rate(db, fc, via, on, strict)
        if first is None:
            continue
        second = _pair_rate(db, via, tc, on, strict)
        if second is not None:
            return first * second
    return None


def convert(
    db: Session,
    amount: float,
    from_ccy: str,
    to_ccy: str,
    on: date | None = None,
) -> float | None:
    rate = get_rate(db, from_ccy, to_ccy, on)
    if rate is None:
        return None
    return float(amount) * rate


def convert_minor(amount, rate: float, places: int = 0):
    """``amount × rate`` rounded half-up (away from zero) to ``places`` — the
    target currency's (pence for pounds, whole rials). Exact: money never goes
    through a float product (a double holds every integer only up to 9e15, and
    a large Iranian company's annual figures in rial pass that; Python's
    round() is also half-to-even, 2.5 → 2). Whole results are ints."""
    from decimal import ROUND_HALF_UP, Decimal
    from app.core.money import plain, to_decimal
    product = to_decimal(amount) * Decimal(repr(float(rate)))
    return plain(product.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))


def convert_or_none(
    db: Session,
    amount: int | float,
    from_ccy: str,
    to_ccy: str,
    on: date | None = None,
) -> int | None:
    """Exact, half-up to ``to_ccy``'s places; None if no rate."""
    from app.core.money import exponent
    rate = get_rate(db, from_ccy, to_ccy, on)
    if rate is None:
        return None
    return convert_minor(amount, rate, exponent(to_ccy))


# A placeholder USD→IRR rate (150,000) used to be seeded here. Entries now
# keep the rate they were converted at, so a made-up rate would have been
# fixed into every USD entry of an Iranian company; migration 053 removes the
# untouched seed row. Rates come from the user or the daily feeds.


def available_currencies(db: Session) -> list[str]:
    """Distinct set of currencies seen in rates + default codes."""
    rows = db.execute(
        select(ExchangeRate.from_currency).where(visible_rates()).distinct()
    ).scalars().all()
    rows2 = db.execute(
        select(ExchangeRate.to_currency).where(visible_rates()).distinct()
    ).scalars().all()
    return sorted(set([*rows, *rows2, DEFAULT_REPORTING_CURRENCY]))
