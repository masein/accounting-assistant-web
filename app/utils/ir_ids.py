"""Iranian identity numbers: the person's national code (کد ملی, 10 digits)
and the legal entity's national id (شناسه ملی, 11 digits), with their check
digits.

Parties used to keep any digits here (0012345678, 1111111111, «123»), and the
مؤدیان readiness check only counted them — the tax organisation then refused
the invoice for the buyer's id. Same algorithms as the public persian-tools
libraries (verifyIranianNationalId / verifyIranianLegalId).
"""
from __future__ import annotations

from app.utils.digits import ascii_digits

_LEGAL_WEIGHTS = (29, 27, 23, 19, 17, 29, 27, 23, 19, 17)


def valid_national_code(value: str | None) -> bool:
    """A person's 10-digit کد ملی: not one digit repeated, mod-11 check digit."""
    v = ascii_digits(value or "").strip()
    if len(v) != 10 or not v.isdigit() or len(set(v)) == 1:
        return False
    s = sum(int(v[i]) * (10 - i) for i in range(9)) % 11
    return int(v[9]) == (s if s < 2 else 11 - s)


def valid_legal_id(value: str | None) -> bool:
    """A legal entity's 11-digit شناسه ملی: weighted mod-11 check digit."""
    v = ascii_digits(value or "").strip()
    if len(v) != 11 or not v.isdigit() or int(v[3:9]) == 0:
        return False
    d = int(v[9]) + 2
    s = sum((d + int(v[i])) * w for i, w in enumerate(_LEGAL_WEIGHTS)) % 11
    return int(v[10]) == (0 if s == 10 else s)


def valid_party_national_id(value: str | None) -> bool:
    """10 digits = a person's national code, 11 = a company's national id."""
    v = ascii_digits(value or "").strip()
    return valid_national_code(v) if len(v) == 10 else valid_legal_id(v) if len(v) == 11 else False


def valid_economic_code(value: str | None) -> bool:
    """شماره اقتصادی: a company's is its 11-digit national id (checked); a
    person's may be their 10-digit national code (checked), or the older
    12-digit / newer 14-digit code, which have no public check digit."""
    v = ascii_digits(value or "").strip()
    if not v.isdigit():
        return False
    if len(v) in (10, 11):
        return valid_party_national_id(v)
    return len(v) in (12, 14)
