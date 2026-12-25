"""#144: a Persian question in a UK (Gregorian-calendar) company was answered for Jalali periods. «این فصل» became the
Jalali season 2026-09-23..2026-12-21, «سه‌ماهه اکتبر تا دسامبر ۲۰۲۶» Dey–Esfand (2026-12-22..2027-03-20) and «ماه
گذشته» Aban (2026-10-23..2026-11-21): the instructions for Iranian books reached every company, and the Persian
words carried the model to Jalali periods. The company's calendar decides, not the language."""
from __future__ import annotations

import asyncio
import uuid
from datetime import date

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models.ai_accountant import AIChatMessage, AIChatSession, AIProposal
from app.models.app_setting import AppSetting
from app.models.invoice import Invoice
from app.services.ai_accountant import orchestrator
from app.services.ai_accountant.date_resolver import asked_span
from app.services.ai_accountant.llm_protocol import ChatMessage, LLMResponse, LLMUsage, ToolCall
from app.services.ai_accountant.orchestrator import run_chat_turn
from app.services.calendar_periods import key_bounds, previous_month_key, quarter_bounds, quarter_key
from app.services.locale_service import DISPLAY_CALENDAR_KEY, book_today, set_display_calendar

TODAY = date(2026, 12, 25)
Q4 = (date(2026, 10, 1), date(2026, 12, 31))


@pytest.mark.parametrize("message,span", [
    ("مالیات بر ارزش افزوده قابل پرداخت من در این فصل چقدر است؟", Q4),
    ("VAT payable this quarter", Q4),
    ("ضريبة القيمة المضافة هذا الربع", Q4), ("مالیات این سه‌ماهه", Q4), ("مالیات این سه ماهه", Q4),
    ("VAT for last quarter", (date(2026, 7, 1), date(2026, 9, 30))), ("مالیات فصل گذشته", (date(2026, 7, 1), date(2026, 9, 30))),
    ("مالیات بر ارزش افزوده قابل پرداخت من برای سه‌ماهه اکتبر تا دسامبر ۲۰۲۶ چقدر است؟", Q4),
    ("VAT from October to December 2026", Q4), ("VAT for October 2026 to December 2026", Q4),
    ("ضريبة القيمة المضافة من أكتوبر إلى ديسمبر 2026", Q4),
    ("فروش از سپتامبر تا نوامبر ۲۰۲۶", (date(2026, 9, 1), date(2026, 11, 30))),
])
def test_the_quarter_or_months_asked_about(message, span):
    assert asked_span(message, TODAY, "gregorian") == span


@pytest.mark.parametrize("message", [
    "", "How much VAT do I owe?", "VAT this quarter vs last quarter", "VAT for the last quarter",
    "VAT from October to December", "VAT from December to October 2026", "VAT this quarter of 2025",
    "VAT from October 2025 to December 2026", "sales from October to December 2026 and January 2027",
    "فاکتورهای فروش ۱ تا ۳۰ نوامبر ۲۰۲۶", "مالیات این فصل تا امروز", "VAT for this quarter since October 2026",
    "مالیات آبان تا آذر ۱۴۰۵",
])
def test_no_quarter_or_months_asked(message):
    assert asked_span(message, TODAY, "gregorian") is None


def test_this_quarter_is_the_company_calendars():
    assert asked_span("مالیات این فصل", TODAY, "jalali") == (date(2026, 12, 22), date(2027, 3, 20))   # Dey–Esfand


def test_a_jalali_period_the_model_sent_a_uk_company_is_replaced(db: Session):
    today = book_today(db)
    season = _span(quarter_bounds(quarter_key(today, "jalali")))
    gregorian_quarter = _span(quarter_bounds(quarter_key(today, "gregorian")))
    assert _period(_turn(db, "مالیات بر ارزش افزوده قابل پرداخت من در این فصل چقدر است؟", "get_tax_summary",
                         season)) == tuple(gregorian_quarter.values())
    # the season after the current one, as the model sent for «سه‌ماهه اکتبر تا دسامبر ۲۰۲۶» on 2026-12-22
    call = _turn(db, "مالیات بر ارزش افزوده قابل پرداخت من برای سه‌ماهه اکتبر تا دسامبر ۲۰۲۶ چقدر است؟",
                 "get_tax_summary", {"from_date": "2026-12-22", "to_date": "2027-03-20"})
    assert _period(call) == ("2026-10-01", "2026-12-31")
    assert (call["result"]["from_date"], call["result"]["to_date"]) == ("2026-10-01", "2026-12-31")
    # «ماه گذشته» sent as the previous Jalali month (Aban)
    jalali_month = _span(key_bounds(previous_month_key(today, "jalali")))
    call = _turn(db, "ماه گذشته چند فاکتور فروش صادر کردم و جمعش چنده؟", "list_invoices", jalali_month)
    assert _period(call) == tuple(_span(key_bounds(previous_month_key(today, "gregorian"))).values())
    assert call["input"]["kind"] == "sales"
    # Jalali-aligned bounds in Jalali ISO are read the same way
    call = _turn(db, "مالیات اکتبر تا دسامبر ۲۰۲۶", "get_tax_summary", {"from_date": "1405-10-01", "to_date": "1405-12-29"})
    assert _period(call) == ("2026-10-01", "2026-12-31")


def test_the_models_own_dates_stand_when_the_words_name_no_period_or_a_jalali_month(db: Session):
    aban = {"from_date": "2026-10-23", "to_date": "2026-11-21"}
    assert _turn(db, "لیست فاکتورهای فروش آبان ۱۴۰۵", "list_invoices", aban)["input"] == aban
    assert _turn(db, "VAT from October to December 2026", "get_tax_summary",
                 {"from_date": "2026-10-01", "to_date": "2026-11-15"})["input"] == {"from_date": "2026-10-01",
                                                                                   "to_date": "2026-11-15"}


def test_a_jalali_company_keeps_its_season(db: Session):
    set_display_calendar(db, "jalali")
    db.commit()
    today = book_today(db)
    season = _span(quarter_bounds(quarter_key(today, "jalali")))
    assert _turn(db, "مالیات این فصل", "get_tax_summary", season)["input"] == season
    aban = {"from_date": "2026-10-23", "to_date": "2026-11-21"}
    assert _turn(db, "لیست فاکتورهای فروش آبان ۱۴۰۵", "list_invoices", aban)["input"] == aban


def test_gregorian_books_are_told_the_jalali_rules_are_not_theirs(db: Session):
    uk = _prompt(db, "مالیات بر ارزش افزوده قابل پرداخت من در این فصل چقدر است؟")
    assert uk.endswith(orchestrator._GREGORIAN_BOOKS)
    assert "the rules above for an Iranian (Jalali-calendar) company do not apply" in uk and "«اکتبر»" in uk
    set_display_calendar(db, "jalali")
    db.commit()
    ir = _prompt(db, "مالیات بر ارزش افزوده قابل پرداخت من در این فصل چقدر است؟")
    assert "Jalali SEASON" in ir and "These books keep the Gregorian calendar" not in ir


@pytest.fixture(autouse=True)
def _isolate(db: Session):
    yield
    for model in (AIChatMessage, AIChatSession, AIProposal, Invoice):
        db.execute(delete(model))
    db.execute(delete(AppSetting).where(AppSetting.key == DISPLAY_CALENDAR_KEY))
    db.commit()


class _FakeClient:
    shape = "fake"

    def __init__(self, scripted):
        self._queue = list(scripted)
        self.prompts: list[str] = []

    async def chat(self, *, system_prompt, tools, messages, model=None, max_tokens=8192):
        self.prompts.append(system_prompt)
        return self._queue.pop(0)


def _done() -> LLMResponse:
    return LLMResponse(message=ChatMessage(role="assistant", text="done"), stop_reason="end_turn",
                       usage=LLMUsage(input_tokens=1, output_tokens=1))


def _turn(db, message: str, name: str, args: dict) -> dict:
    call = LLMResponse(message=ChatMessage(role="assistant", text=None, tool_calls=[
        ToolCall(id=f"call_{uuid.uuid4().hex[:8]}", name=name, input=dict(args))]),
        stop_reason="tool_use", usage=LLMUsage(input_tokens=1, output_tokens=1))
    result = asyncio.run(run_chat_turn(db, user_id="u1", user_message=message, client=_FakeClient([call, _done()])))
    return next(c for c in result.tool_calls if c["name"] == name)


def _prompt(db, message: str) -> str:
    client = _FakeClient([_done()])
    asyncio.run(run_chat_turn(db, user_id="u1", user_message=message, client=client))
    return client.prompts[0]


def _span(bounds: tuple[date, date]) -> dict:
    return {"from_date": bounds[0].isoformat(), "to_date": bounds[1].isoformat()}


def _period(call: dict) -> tuple[str, str]:
    return call["input"]["from_date"], call["input"]["to_date"]
