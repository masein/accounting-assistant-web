"""Effective-dated tax-rate resolution + standard-rate seeding.

``tax_rate_for(db, code, on_date)`` returns the rate in force on ``on_date`` for
a tax code, so an invoice dated before a rate change uses the old rate and one
after uses the new rate (§7.6). Standard rates ship seeded per jurisdiction,
including a historical change so the effective-dating is real, not theoretical.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.tax_rate import TaxRate

# Tax treatments (§7.3). Only `standard` charges output tax; zero_rated/exempt
# charge none; reverse_charge shifts the liability to the customer (cross-border
# B2B) and nets to zero, recorded as a notional figure for the return.
TREATMENTS = ("standard", "zero_rated", "exempt", "reverse_charge")

# The company's country (its reporting locale) → the jurisdiction of its seeded
# rates, and the treatments its VAT law has where not all of them: Iran's VAT
# has no reverse charge (#1).
LOCALE_JURISDICTION = {"uk": "UK", "ir": "IR", "om": "OM", "ae": "AE"}
JURISDICTION_TREATMENTS = {"IR": ("standard", "zero_rated", "exempt")}
# how a message names them to the reader
JURISDICTION_NAMES = {"UK": "the UK", "IR": "Iran", "OM": "Oman", "AE": "the UAE"}
# A company in these jurisdictions bills only its own country's tax codes, and
# a code only on dates it is in force (#124, #141, #179; #1 is still open for IR).
OWN_CODES_ONLY = frozenset({"OM", "AE", "UK"})
# Codes that carry their treatment: an Omani zero-rated or exempt supply is
# one by its code, so it is not reported as a standard-rated supply at 0%.
CODE_TREATMENTS = {"OM_VAT_ZERO": "zero_rated", "OM_VAT_ZERO_FOOD_2026": "zero_rated",
                   "OM_VAT_EXEMPT": "exempt",
                   "AE_VAT_ZERO": "zero_rated", "AE_VAT_EXEMPT": "exempt",
                   "AE_VAT_REVERSE_CHARGE": "reverse_charge",
                   "UK_VAT_ZERO_DOMESTIC_ELECTRICITY": "zero_rated"}
TREATMENT_NAMES = {"standard": "The standard rate", "zero_rated": "Zero rating",
                   "exempt": "Exemption", "reverse_charge": "Reverse charge"}

# Standard rates per jurisdiction, each with a real historical change so the
# effective-dated selection is exercised. (Dates mirror real VAT changes.)
_SEED_RATES: list[tuple[str, str, str, float, str, str | None]] = [
    # (code, jurisdiction, description, rate, effective_from, effective_to)
    # 15% from 1 Dec 2008 to 31 Dec 2009 (the temporary cut), 17.5% again until 3 Jan 2011 (#82)
    ("UK_VAT_STANDARD", "UK", "UK VAT standard rate", 15.0, "2008-12-01", "2009-12-31"),
    ("UK_VAT_STANDARD", "UK", "UK VAT standard rate", 17.5, "2010-01-01", "2011-01-03"),
    ("UK_VAT_STANDARD", "UK", "UK VAT standard rate", 20.0, "2011-01-04", None),
    ("UK_VAT_REDUCED", "UK", "UK VAT reduced rate", 5.0, "2008-12-01", None),
    ("UK_VAT_ZERO", "UK", "UK VAT zero rate", 0.0, "2008-12-01", None),
    # Domestic electricity in Great Britain (not Northern Ireland, which stays
    # at 5%) is zero-rated from 1 Oct 2026 to 31 Mar 2027 (HMRC Revenue and
    # Customs Brief 10 (2026)). The end date lives here only: change it here.
    ("UK_VAT_ZERO_DOMESTIC_ELECTRICITY", "UK", "UK VAT zero rate: domestic electricity (Great Britain)",
     0.0, "2026-10-01", "2027-03-31"),
    ("IR_VAT_STANDARD", "IR", "Iran VAT standard rate", 8.0, "2015-03-21", "2019-03-20"),
    ("IR_VAT_STANDARD", "IR", "Iran VAT standard rate", 9.0, "2019-03-21", "2024-03-19"),
    # 10% from 1 Farvardin 1403 (2024-03-20), the budget law's rate
    ("IR_VAT_STANDARD", "IR", "Iran VAT standard rate", 10.0, "2024-03-20", None),
    ("IR_VAT_ZERO", "IR", "Iran VAT zero rate", 0.0, "2015-03-21", None),
    # Oman: VAT from 16 Apr 2021 (Royal Decree 121/2020). From 1 Oct 2026 zero
    # rating extends to meat, fish, dairy, eggs, fresh produce, coffee, tea,
    # spices and medicines: a code of its own, in force from that day only.
    ("OM_VAT_STANDARD", "OM", "Oman VAT standard rate", 5.0, "2021-04-16", None),
    ("OM_VAT_ZERO", "OM", "Oman VAT zero rate", 0.0, "2021-04-16", None),
    ("OM_VAT_EXEMPT", "OM", "Oman VAT exempt supply", 0.0, "2021-04-16", None),
    ("OM_VAT_ZERO_FOOD_2026", "OM", "Oman VAT zero rate: basic food and medicines", 0.0, "2026-10-01", None),
    # UAE: VAT from 1 Jan 2018 (Federal Decree-Law 8/2017). A reverse-charge
    # line (imports) carries the 5% for the notional output and input tax.
    ("AE_VAT_STANDARD", "AE", "UAE VAT standard rate", 5.0, "2018-01-01", None),
    ("AE_VAT_ZERO", "AE", "UAE VAT zero rate", 0.0, "2018-01-01", None),
    ("AE_VAT_EXEMPT", "AE", "UAE VAT exempt supply", 0.0, "2018-01-01", None),
    ("AE_VAT_REVERSE_CHARGE", "AE", "UAE VAT reverse charge", 5.0, "2018-01-01", None),
]

# A row an earlier seed got wrong, as that seed left it: (code, effective_from)
# → (rate, effective_to). Found exactly so, it takes the seed's values now; a
# row the company changed doesn't match and is left alone.
_SEED_CORRECTIONS: dict[tuple[str, str], tuple[float, str | None]] = {
    ("UK_VAT_STANDARD", "2008-12-01"): (17.5, "2011-01-03"),      # #82: 15% until 31 Dec 2009
}


def seed_tax_rates(db: Session) -> int:
    """Insert the standard rate rows that don't already exist (idempotent by
    code + effective_from), and close a seeded rate the code has since ended:
    Iran's 9% was open-ended until the 10% of 1403 was added. A row an earlier
    seed got wrong (``_SEED_CORRECTIONS``) is corrected. A row the company
    changed (another rate, or an end date of its own) is left alone.
    Returns the number of rows inserted, closed or corrected."""
    inserted = 0
    for code, juris, desc, rate, eff_from, eff_to in _SEED_RATES:
        ef = date.fromisoformat(eff_from)
        existing = db.execute(
            select(TaxRate).where(TaxRate.code == code, TaxRate.effective_from == ef)
        ).scalars().first()
        if existing is not None:
            old = _SEED_CORRECTIONS.get((code, eff_from))
            if old is not None and float(existing.rate) == old[0] and existing.effective_to == (
                    date.fromisoformat(old[1]) if old[1] else None):
                existing.rate = rate
                existing.effective_to = date.fromisoformat(eff_to) if eff_to else None
                inserted += 1
                continue
            if eff_to and existing.effective_to is None and float(existing.rate) == rate:
                existing.effective_to = date.fromisoformat(eff_to)
                inserted += 1
            continue
        db.add(TaxRate(
            code=code, jurisdiction=juris, description=desc, rate=rate,
            effective_from=ef, effective_to=(date.fromisoformat(eff_to) if eff_to else None),
        ))
        inserted += 1
    if inserted:
        db.commit()
    return inserted


def tax_rate_for(db: Session, code: str, on_date: date) -> float | None:
    """The rate (percent) in effect for ``code`` on ``on_date``, or None if no
    row covers that date. Picks the latest-starting window that contains it."""
    if not code:
        return None
    rows = db.execute(
        select(TaxRate).where(
            TaxRate.code == code,
            TaxRate.effective_from <= on_date,
        ).order_by(TaxRate.effective_from.desc())
    ).scalars().all()
    for r in rows:
        if r.effective_to is None or r.effective_to >= on_date:
            return float(r.rate)
    return None


def standard_vat_code(db: Session) -> str | None:
    """The company's own standard-rate code (its reporting locale's), e.g.
    ``UK_VAT_STANDARD``, or None for a locale without one. One place for the
    invoice API, the assistant and time billing (#122)."""
    from app.services.locale_service import get_reporting_locale
    juris = LOCALE_JURISDICTION.get((get_reporting_locale(db) or "").strip().lower())
    return f"{juris}_VAT_STANDARD" if juris else None


def code_jurisdiction(db: Session, code: str) -> str | None:
    """The jurisdiction a tax code belongs to, or None for an unknown code."""
    return db.execute(
        select(TaxRate.jurisdiction).where(TaxRate.code == code).limit(1)
    ).scalar_one_or_none()


def rates_in_force(db: Session, jurisdiction: str, on_date: date) -> list[Decimal]:
    """The distinct rates (percent, highest first) of a jurisdiction's tax codes
    in force on ``on_date``. Empty when none are set up for it."""
    rows = db.execute(
        select(TaxRate.rate).where(
            TaxRate.jurisdiction == jurisdiction,
            TaxRate.effective_from <= on_date,
            (TaxRate.effective_to.is_(None)) | (TaxRate.effective_to >= on_date),
        )
    ).scalars().all()
    return sorted({Decimal(str(r)).normalize() for r in rows}, reverse=True)


def list_tax_rates(db: Session, code: str | None = None) -> list[TaxRate]:
    q = select(TaxRate).order_by(TaxRate.code, TaxRate.effective_from)
    if code:
        q = q.where(TaxRate.code == code)
    return list(db.execute(q).scalars().all())
