"""Locale-aware formatting for documents: money, dates, digits, amount-in-words.

`ir` → Persian digits, Jalali dates, Persian words. `uk`/default/`ar` → Latin
digits, Gregorian dates, English (Arabic) words. Currency follows the company.
"""
from __future__ import annotations

from datetime import date, datetime

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

# How a currency shows, as js/02b-money.js SYMBOLS (#143): £/$/€ before («£12.50»), others after («12 AED»).
CURRENCY_SYMBOL = {
    "IRR": "ریال", "IRT": "تومان", "USD": "$", "EUR": "€", "GBP": "£", "AED": "AED", "TRY": "₺",
}
_LEADING_SYMBOLS = ("$", "€", "£", "¥")  # as js/02b-money.js LEADING
_PERSIAN_LOCALES = ("ir", "fa")  # Persian is «ir» on a document, «fa» on a screen
_RTL_LOCALES = _PERSIAN_LOCALES + ("ar",)
# Currency words for English amount-in-words.
_CCY_WORD_EN = {
    "GBP": "pounds", "USD": "dollars", "EUR": "euros", "IRR": "rials",
    "AED": "dirhams", "TRY": "lira",
}
# Currency words for Persian amount-in-words.
_CCY_WORD_FA = {"IRR": "ریال", "USD": "دلار", "EUR": "یورو", "GBP": "پوند"}
# The hundredth of each, for an amount with pence (docs/PLAN_PENCE.md).
_MINOR_WORD_EN = {"GBP": "pence", "USD": "cents", "EUR": "cents", "AED": "fils", "TRY": "kuruş"}
_MINOR_WORD_FA = {"GBP": "پنس", "USD": "سنت", "EUR": "سنت"}
_CCY_WORD_AR = {"OMR": "ريال عماني", "AED": "درهم", "GBP": "جنيه إسترليني", "USD": "دولار", "EUR": "يورو"}
_MINOR_WORD_AR = {"OMR": "بيسة", "AED": "فلس", "GBP": "بنس", "USD": "سنت", "EUR": "سنت"}


def fmt_amount(amount, currency: str | None, locale: str | None = None) -> str:
    """A grouped amount with its currency's places, no symbol, as js/02b-money.js (#143):
    «1,234.56», «۲٬۵۰۰٬۰۰۰», «⁦-9,392.00⁩» in ar, «⁦−۹٬۳۹۲٫۰۰⁩» in fa. It was int(round()): pence went."""
    return _fmt_signed(amount, currency, locale)


def _fmt_signed(amount, currency: str | None, locale: str | None, symbol: str = "") -> str:
    from app.core.money import exponent, quantize, to_decimal
    try:
        v = to_decimal(amount or 0)
    except ValueError:
        v = to_decimal(0)
    places = exponent(currency) if currency else 0
    q = to_decimal(quantize(v, currency)) if currency else to_decimal(int(round(float(v))))
    text = f"{abs(q):,.{places}f}"
    if persian_digits(locale):
        text = to_persian_digits(text.replace(",", "٬").replace(".", "٫"))
    text = symbol + text
    if q < 0:
        minus = "−" if persian_digits(locale) else "-"
        text = f"\u2066{minus}{text}\u2069" if is_rtl(locale) else f"-{text}"
    return text


def is_rtl(locale: str | None) -> bool:
    """The document's layout runs right to left: Persian and Arabic."""
    return (locale or "").lower() in _RTL_LOCALES


def persian_digits(locale: str | None) -> bool:
    """Persian figures (۰-۹) and Jalali dates: Persian only, not Arabic (#142)."""
    return (locale or "").lower() in _PERSIAN_LOCALES


def to_persian_digits(text: str) -> str:
    return str(text).translate(_PERSIAN_DIGITS)


def fmt_digits(text: str, locale: str | None) -> str:
    """A figure (a quantity, hours) in the document's digits, «۲٫۵» on a Persian
    one. Not for a document's number: a code prints as it was typed."""
    if not persian_digits(locale):
        return str(text)
    import re
    return to_persian_digits(re.sub(r"(?<=\d)\.(?=\d)", "٫", str(text)))


def fmt_money(amount, currency: str | None, locale: str | None) -> str:
    """Thousands-grouped amount with the currency symbol and the currency's
    places, as formatMoney(…, {symbol: true}) (#143): «£1,234.56», «⁦-£9,392.00⁩», «1,050.00 AED»."""
    ccy = (currency or "").upper()
    symbol = CURRENCY_SYMBOL.get(ccy, ccy)
    if symbol in _LEADING_SYMBOLS:
        return _fmt_signed(amount, ccy, locale, symbol)
    return f"{fmt_amount(amount, ccy or None, locale)} {symbol}".strip()


def _to_date(d) -> date | None:
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    return None


def fmt_date(d, locale: str | None) -> str:
    dd = _to_date(d)
    if dd is None:
        return "-"
    if persian_digits(locale):
        try:
            import jdatetime
            j = jdatetime.date.fromgregorian(date=dd)
            return to_persian_digits(f"{j.year:04d}/{j.month:02d}/{j.day:02d}")
        except Exception:
            return to_persian_digits(dd.isoformat())
    return dd.isoformat()


def amount_in_words(amount, currency: str | None, locale: str | None) -> str:
    """«One hundred and twenty pounds and fifty pence»: the pence in words
    too (they were rounded away), none for a currency without places."""
    from app.core.money import exponent, quantize, to_decimal
    ccy = (currency or "").upper()
    try:
        v = quantize(to_decimal(amount or 0), ccy) if ccy else to_decimal(int(round(float(amount or 0))))
    except (TypeError, ValueError):
        v = to_decimal(0)
    n = int(v)
    places = exponent(ccy) if ccy else 0
    minor = int(round((to_decimal(v) - n) * (10 ** places))) if places else 0
    if (locale or "").lower() == "ar":
        try:
            from num2words import num2words
            out = f"{num2words(n, lang='ar')} {_CCY_WORD_AR.get(ccy, ccy)}".strip()
            if minor:
                out += f" و {num2words(minor, lang='ar')} {_MINOR_WORD_AR.get(ccy, '')}".rstrip()
            return out
        except Exception:
            return f"{n:,}"
    if persian_digits(locale):
        try:
            from num2fawords import words
            w = words(n)
            unit = _CCY_WORD_FA.get(ccy, ccy)
            out = f"{w} {unit}".strip()
            if minor:
                out += f" و {words(minor)} {_MINOR_WORD_FA.get(ccy, '')}".rstrip()
            return out
        except Exception:
            return to_persian_digits(f"{n:,}")
    try:
        from num2words import num2words
        w = num2words(n, lang="en")
        unit = _CCY_WORD_EN.get(ccy, ccy.lower())
        out = f"{w} {unit}".strip()
        if minor:
            out += f" and {num2words(minor, lang='en')} {_MINOR_WORD_EN.get(ccy, 'cents')}"
        return out.capitalize()
    except Exception:
        return f"{n:,}"
