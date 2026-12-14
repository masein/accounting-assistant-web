"""#65: the month a question asks about ("October 2026", "last month", «أكتوبر 2026», «اکتبر ۲۰۲۶») is worked out
on the server for list_invoices and get_tax_summary. "How many sales invoices in October 2026?" came to list_invoices
as {} (every open invoice, sales and purchases mixed); "VAT payable for last month" to get_tax_summary as the
quarter. Dates the model chose itself (a week, "since October") always stand."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.ai_accountant import AIChatMessage, AIChatSession, AIProposal
from app.models.invoice import Invoice
from app.models.payment import Payment
from app.services.ai_accountant.date_resolver import asked_month
from app.services.ai_accountant.llm_protocol import ChatMessage, LLMResponse, LLMUsage, ToolCall
from app.services.ai_accountant.orchestrator import run_chat_turn
from app.services.calendar_periods import company_calendar, key_bounds, previous_month_key, quarter_bounds, quarter_key
from app.services.locale_service import book_today

TODAY = date(2026, 12, 6)
OCT = ("2026-10-01", "2026-10-31")


@pytest.mark.parametrize("message,key", [
    ("How many sales invoices in October 2026?", "2026-10"), ("VAT for Oct. 2026", "2026-10"),
    ("sales in Sept 2026 pls", "2026-09"), ("invoices in May 2025", "2025-05"),
    ("wat is my vat payabel for last mnth", "2026-11"), ("VAT for last month", "2026-11"),
    ("sales this month", "2026-12"), ("VAT to pay for last month", "2026-11"), ("VAT for last month at 20%", "2026-11"),
    ("Sales to Acme in October 2026", "2026-10"), ("top 10 sales in October 2026", "2026-10"),
    ("ما هي ضريبة القيمة المضافة المستحقة لشهر أكتوبر 2026؟", "2026-10"),
    ("ما هي ضريبة القيمة المضافة المستحقة لشهر تشرين الأول ٢٠٢٦؟", "2026-10"), ("مبيعات لأكتوبر 2026", "2026-10"),
    ("ضريبة الشهر الماضي", "2026-11"), ("مالیات بر ارزش افزوده فروش من در اکتبر ۲۰۲۶ چقدر بود؟", "2026-10"),
    ("چند تا فاکتور فروش در اکتبر ۲۰۲۶ داریم؟", "2026-10"), ("فروش ماه گذشته", "2026-11"),
])
def test_the_month_asked_about(message, key):
    assert asked_month(message, TODAY, "gregorian") == key


@pytest.mark.parametrize("message", [
    "How much VAT do I owe?", "", "Invoices for Jun Li", "Jan Smith's invoices", "may I see sales", "VAT for October",
    "VAT from October to December 2026", "sales in October 2026 and November 2026", "the invoice dated 3 October 2026",
    "3rd of October 2026", "VAT for Q4 2026, October 2026 included", "invoices since October 2026",
    "October 2026 to now", "Was October 2026 VAT higher than September's?", "VAT for the last 3 months",
    "sales over the last month",                                       # "the last month": maybe the past 30 days
    # a range word away from the month, part of a month, a total, a second year (review of 2026-12-06)
    "I started trading in October 2026, how much VAT do I owe in total?", "VAT since the start of October 2026",
    "sales up to the end of October 2026", "total VAT through end of October 2026",
    "sales in the first week of October 2026", "VAT for the first half of October 2026",
    "sales in October 2026 excluding week 1", "VAT for H2 2026, starting with October 2026",
    "How many sales invoices in October 2026? And in 2025?", "how much VAT for last month and the month before",
    # Arabic
    "ضريبة الربع الذي يشمل أكتوبر 2026", "مبيعات منذ بداية أكتوبر 2026", "الضريبة حتى نهاية أكتوبر 2026",
    "ضريبة الأسبوع الأول من أكتوبر 2026", "ضريبة النصف الأول من أكتوبر 2026", "إجمالي الضريبة لأكتوبر 2026",
    "مبيعات أكتوبر 2026 باستثناء الأسبوع الأول", "ضريبة الشهر الماضي والشهر الذي قبله",
    "كم فاتورة مبيعات في أكتوبر 2026؟ وفي 2025؟",
    # Persian
    "فروش دو ماه گذشته", "فروش ۲ ماه پیش", "فروش از اکتبر ۲۰۲۶", "فروش از ابتدای اکتبر ۲۰۲۶",
    "مالیات تا پایان اکتبر ۲۰۲۶", "فروش هفته اول اکتبر ۲۰۲۶", "مالیات نیمه اول اکتبر ۲۰۲۶",
    "مجموع مالیات اکتبر ۲۰۲۶", "فروش اکتبر ۲۰۲۶ بجز هفته اول", "مالیات ماه گذشته و ماه قبلش",
    "فروش اکتبر ۲۰۲۶ و ۲۰۲۵",
])
def test_no_single_month_asked(message):
    assert asked_month(message, TODAY, "gregorian") is None


def test_last_month_is_the_company_calendars():
    assert asked_month("فروش ماه گذشته", TODAY, "jalali") == "1405-08"      # Aban 1405


def test_sales_invoices_in_a_named_month(db: Session):
    _invoice(db, "sales", date(2026, 9, 30), "S-SEP")
    _invoice(db, "sales", date(2026, 11, 30), "S-NOV")
    _invoice(db, "purchase", date(2026, 10, 15), "P-OCT")
    db.commit()
    call = _turn(db, "How many sales invoices in October 2026?", "list_invoices", {})
    assert call["input"]["kind"] == "sales" and _period(call) == OCT
    assert call["result"]["count"] == 0
    _invoice(db, "sales", date(2026, 10, 5), "S-OCT")
    db.commit()
    call = _turn(db, "How many sales invoices in October 2026?", "list_invoices", {})
    assert [i["number"] for i in call["result"]["invoices"]] == ["S-OCT"]
    call = _turn(db, "فواتير المشتريات لشهر أكتوبر 2026", "list_invoices", {})
    assert call["input"]["kind"] == "purchase"
    assert [i["number"] for i in call["result"]["invoices"]] == ["P-OCT"]


def test_paid_invoices_count_in_a_named_month(db: Session):
    """'How many sales invoices in October 2026?' counts every issued October sales invoice, paid or not, but no
    draft, voided or canceled one; the model's own open_only (e.g. for 'unpaid sales invoices') stands."""
    _invoice(db, "sales", date(2026, 10, 5), "S-OCT-OPEN")
    _invoice(db, "sales", date(2026, 10, 20), "S-OCT-PAID", status="paid")
    _invoice(db, "sales", date(2026, 10, 21), "S-OCT-VOID", status="voided")
    _invoice(db, "sales", date(2026, 10, 22), "S-OCT-DRAFT", status="draft")
    _invoice(db, "sales", date(2026, 10, 23), "S-OCT-CANCELED", status="canceled")
    db.flush()
    paid = db.query(Invoice).filter_by(number="S-OCT-PAID").one()
    db.add(Payment(invoice_id=paid.id, date=date(2026, 10, 25), amount=100_00, currency="GBP", direction="in"))
    db.commit()
    call = _turn(db, "How many sales invoices in October 2026?", "list_invoices", {})
    assert call["input"]["open_only"] is False and call["result"]["count"] == 2
    assert sorted(i["number"] for i in call["result"]["invoices"]) == ["S-OCT-OPEN", "S-OCT-PAID"]
    call = _turn(db, "Unpaid sales invoices in October 2026", "list_invoices", {"open_only": True})
    assert call["input"]["open_only"] is True and _period(call) == OCT
    assert [i["number"] for i in call["result"]["invoices"]] == ["S-OCT-OPEN"]
    assert "open_only" not in _turn(db, "VAT for October 2026", "get_tax_summary", {})["input"]


@pytest.mark.parametrize("message", [
    "How many unpaid sales invoices in October 2026?", "Which sales invoices of October 2026 are still open?",
    "What do customers owe on sales invoices of October 2026?",
    "فواتير المبيعات غير المدفوعة لشهر أكتوبر 2026", "كم فاتورة مبيعات مستحقة في أكتوبر 2026؟",
    "فاکتورهای فروش پرداخت نشده اکتبر ۲۰۲۶", "مانده فاکتورهای فروش اکتبر ۲۰۲۶",
])
def test_unpaid_in_a_named_month_keeps_the_open_only_default(db: Session, message):
    """The model left open_only out of an 'unpaid' question: the tool's default (open ones only) stands."""
    _invoice(db, "sales", date(2026, 10, 5), "S-OCT-OPEN")
    _invoice(db, "sales", date(2026, 10, 20), "S-OCT-PAID", status="paid")
    _invoice(db, "sales", date(2026, 10, 21), "S-OCT-VOID", status="voided")
    _invoice(db, "sales", date(2026, 10, 22), "S-OCT-DRAFT", status="draft")
    db.flush()
    paid = db.query(Invoice).filter_by(number="S-OCT-PAID").one()
    db.add(Payment(invoice_id=paid.id, date=date(2026, 10, 25), amount=100_00, currency="GBP", direction="in"))
    db.commit()
    call = _turn(db, message, "list_invoices", {"kind": "sales"})
    assert "open_only" not in call["input"] and _period(call) == OCT
    assert [i["number"] for i in call["result"]["invoices"]] == ["S-OCT-OPEN"]


def test_vat_for_last_month_is_the_previous_month_not_the_quarter(db: Session):
    first, last = key_bounds(previous_month_key(book_today(db), company_calendar(db)))
    call = _turn(db, "wat is my vat payabel for last mnth", "get_tax_summary", _quarter(db, "gregorian"))
    assert _period(call) == (first.isoformat(), last.isoformat())
    assert (call["result"]["from_date"], call["result"]["to_date"]) == _period(call)
    call = _turn(db, "ما هي ضريبة القيمة المضافة المستحقة لشهر أكتوبر 2026؟", "get_tax_summary",
                 _quarter(db, "gregorian"))
    assert _period(call) == OCT
    # the Jalali season the model sent a Persian question in a UK book (2026-09-23..2026-12-21)
    call = _turn(db, "مالیات بر ارزش افزوده فروش من در اکتبر ۲۰۲۶ چقدر بود؟", "get_tax_summary",
                 _quarter(db, "jalali"))
    assert _period(call) == OCT
    assert _period(_turn(db, "VAT for October 2026", "get_tax_summary", {})) == OCT


@pytest.mark.parametrize("message", ["VAT for October 2026", "VAT for the first week of October 2026",
                                     "VAT since October 2026", "VAT from September 2026 to October 2026"])
@pytest.mark.parametrize("dates", [
    {"from_date": "2026-10-01", "to_date": "2026-10-07"},           # a week inside the month
    {"from_date": "2026-10-01", "to_date": "today"},                 # since the month: in Q4 also the quarter start
    {"from_date": "2026-10-01"},                                     # the same, to_date left to the tool
    {"from_date": "2026-09-01", "to_date": "2026-10-31"},           # past the month on one side
    {"to_date": "2026-10-31"},                                       # up to the month
])
def test_the_models_own_range_is_kept(db: Session, message, dates):
    dates = {k: book_today(db).isoformat() if v == "today" else v for k, v in dates.items()}
    assert _turn(db, message, "get_tax_summary", dates)["input"] == dates


def test_every_call_in_the_turn_gets_the_same_guard(db: Session):
    sep = {"from_date": "2026-09-01", "to_date": "2026-09-30"}
    week = {"from_date": "2026-10-01", "to_date": "2026-10-07"}
    first, second = _turn(db, "VAT for October 2026", "get_tax_summary", week, _quarter(db, "gregorian"))
    assert first["input"] == week and _period(second) == OCT
    first, second = _turn(db, "VAT for October 2026", "get_tax_summary", _quarter(db, "gregorian"), sep)
    assert _period(first) == OCT and second["input"] == sep


def test_kind_is_only_guessed_with_a_month(db: Session):
    assert _turn(db, "show my sales invoices", "list_invoices", {})["input"] == {}
    call = _turn(db, "invoices for Bill in October 2026", "list_invoices", {})
    assert "kind" not in call["input"] and _period(call) == OCT
    call = _turn(db, "sales invoices due in October 2026", "list_invoices", {"kind": "sales"})
    assert call["input"] == {"kind": "sales"}                           # due dates, not issue dates


@pytest.fixture(autouse=True)
def _isolate(db: Session):
    yield
    for model in (AIChatMessage, AIChatSession, AIProposal, Payment, Invoice):
        db.execute(delete(model))
    db.commit()


class _FakeClient:
    shape = "fake"

    def __init__(self, scripted):
        self._queue = list(scripted)

    async def chat(self, *, system_prompt, tools, messages, model=None, max_tokens=8192):
        return self._queue.pop(0)


def _turn(db, message: str, name: str, args: dict, *more: dict):
    call = LLMResponse(message=ChatMessage(role="assistant", text=None, tool_calls=[
        ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=name, input=dict(a)) for a in (args, *more)]),
        stop_reason="tool_use", usage=LLMUsage(input_tokens=1, output_tokens=1))
    done = LLMResponse(message=ChatMessage(role="assistant", text="done"), stop_reason="end_turn",
                       usage=LLMUsage(input_tokens=1, output_tokens=1))
    result = asyncio.run(run_chat_turn(db, user_id="u1", user_message=message, client=_FakeClient([call, done])))
    calls = [c for c in result.tool_calls if c["name"] == name]
    return calls if more else calls[0]


def _quarter(db, cal: str) -> dict:
    """The whole current quarter (the Jalali season for "jalali"): what the model falls back to for VAT."""
    first, last = quarter_bounds(quarter_key(book_today(db), cal))
    return {"from_date": first.isoformat(), "to_date": last.isoformat()}


def _period(call: dict) -> tuple[str, str]:
    return call["input"]["from_date"], call["input"]["to_date"]


def _invoice(db, kind: str, issued: date, number: str, status: str = "issued") -> None:
    db.add(Invoice(number=number, kind=kind, status=status, issue_date=issued, due_date=issued,
                   amount=100_00, currency="GBP"))
