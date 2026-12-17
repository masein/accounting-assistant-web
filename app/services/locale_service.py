"""Reporting locale setting: controls which statement template is used.

- "default" — the generic IFRS-style layout (existing behavior).
- "ir" — the Iranian standard template (صورت سود و زیان, صورت وضعیت مالی, ...).
- "uk" — UK FRS 102 Section 1A (Companies Act 2006 formats).
- "om" — an Omani company: the default layout, Oman's VAT codes (#124).

Stored in AppSetting under the `reporting_locale` key.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.app_setting import AppSetting

REPORTING_LOCALE_KEY = "reporting_locale"
DEFAULT_LOCALE = "default"
SUPPORTED_LOCALES = frozenset({"default", "ir", "uk", "om"})

# The book's own clock: "today" for an entry is the day where the company is, not the server's (UTC)
# day — an Iranian entry said at 00:45 Tehran time otherwise lands on the previous day, Jalali month or
# VAT season (#13). Emirati books (and Omani ones made before the "om" locale) have no locale of their
# own ("default"), so their country is read from the base currency; a book with neither keeps the server's date.
LOCALE_TIMEZONES = {"ir": "Asia/Tehran", "uk": "Europe/London", "om": "Asia/Muscat"}
CURRENCY_TIMEZONES = {"OMR": "Asia/Muscat", "AED": "Asia/Dubai", "GBP": "Europe/London"}

DISPLAY_CALENDAR_KEY = "display_calendar"
SUPPORTED_CALENDARS = frozenset({"gregorian", "jalali"})


def _default_calendar_for_locale(locale: str) -> str:
    return "jalali" if (locale or "").strip().lower() == "ir" else "gregorian"


def get_display_calendar(db: Session) -> str:
    """Read the display-calendar setting. Defaults to Jalali when the
    reporting locale is 'ir', Gregorian otherwise."""
    row = db.execute(
        select(AppSetting).where(AppSetting.key == DISPLAY_CALENDAR_KEY)
    ).scalar_one_or_none()
    if row and (row.value or "").strip() in SUPPORTED_CALENDARS:
        return row.value.strip()
    return _default_calendar_for_locale(get_reporting_locale(db))


def set_display_calendar(db: Session, calendar: str) -> str:
    value = (calendar or "").strip().lower()
    if value not in SUPPORTED_CALENDARS:
        raise ValueError(f"Unsupported calendar '{calendar}'. Supported: {sorted(SUPPORTED_CALENDARS)}")
    row = db.execute(
        select(AppSetting).where(AppSetting.key == DISPLAY_CALENDAR_KEY)
    ).scalar_one_or_none()
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=DISPLAY_CALENDAR_KEY, value=value))
    db.flush()
    return value


def get_reporting_locale(db: Session) -> str:
    # In a tenant-scoped request the company's own locale wins.
    from app.db.tenant import get_current_company
    cid = get_current_company()
    if cid:
        import uuid
        from app.models.company import Company
        try:
            cid = uuid.UUID(str(cid))  # ContextVar holds a str; PK is UUID
        except (ValueError, TypeError):
            cid = None
        company = db.get(Company, cid) if cid else None
        if company and (company.locale or "").strip() in SUPPORTED_LOCALES:
            return company.locale.strip()
    row = db.execute(
        select(AppSetting).where(AppSetting.key == REPORTING_LOCALE_KEY)
    ).scalar_one_or_none()
    if row and (row.value or "").strip() in SUPPORTED_LOCALES:
        return row.value.strip()
    return DEFAULT_LOCALE


def _now() -> datetime:
    """The current instant (the one clock book_today reads; tests replace it)."""
    return datetime.now(timezone.utc)


def timezone_of(locale: str | None, base_currency: str | None) -> str | None:
    """A book's IANA timezone from its locale, else its base currency's country; None if neither says."""
    return LOCALE_TIMEZONES.get((locale or "").strip().lower()) or \
        CURRENCY_TIMEZONES.get((base_currency or "").strip().upper())


def today_in(tz: str | None) -> date:
    """Today's date in the timezone `tz` (the server's local date when None), on the clock book_today reads."""
    return _now().astimezone(ZoneInfo(tz) if tz else None).date()


def book_timezone(db: Session) -> str | None:
    """The company's IANA timezone: from its locale, else its base currency's country; None if unknown."""
    tz = LOCALE_TIMEZONES.get(get_reporting_locale(db))
    if tz:
        return tz
    from app.db.tenant import get_current_company
    cid = get_current_company()
    if cid:
        import uuid
        from app.models.company import Company
        try:
            company = db.get(Company, uuid.UUID(str(cid)))
        except (ValueError, TypeError):
            company = None
        if company is not None:
            return CURRENCY_TIMEZONES.get((company.base_currency or "").strip().upper())
    return None


def book_today(db: Session) -> date:
    """Today's date where the company is (book_timezone), else the server's local date."""
    return today_in(book_timezone(db))


def set_reporting_locale(db: Session, locale: str) -> str:
    value = (locale or "").strip().lower() or DEFAULT_LOCALE
    if value not in SUPPORTED_LOCALES:
        raise ValueError(f"Unsupported locale '{locale}'. Supported: {sorted(SUPPORTED_LOCALES)}")
    # The read path prefers the tenant company's locale, so update it too —
    # otherwise the saved value is shadowed and appears to reset on refresh.
    from app.services.fx_service import _current_company_row
    company = _current_company_row(db)
    if company is not None:
        company.locale = value
    row = db.execute(
        select(AppSetting).where(AppSetting.key == REPORTING_LOCALE_KEY)
    ).scalar_one_or_none()
    if row:
        row.value = value
    else:
        db.add(AppSetting(key=REPORTING_LOCALE_KEY, value=value))
    db.flush()
    return value
