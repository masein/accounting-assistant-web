"""Common questions answered from the books without the model (scenarios
N10, N11, roadmap ROADMAP_ANDROID_CHAT P0.6)."""
from __future__ import annotations

import pytest

from app.services.ai_accountant.fast_paths import match
from tests.test_ai_guardrails import D, _login, co  # noqa: F401  (fixture)


@pytest.mark.parametrize("message, intent", [
    ("موجودی چقدره؟", "cash"),
    ("how much cash do we have?", "cash"),
    ("What's in the bank?", "cash"),
    ("نقدینگی", "cash"),
    ("who owes us?", "receivables"),
    ("کی بهم بدهکاره؟", "receivables"),
    ("فاکتورهای پرداخت‌نشده", "receivables"),
    ("what do we owe?", "payables"),
    ("به کی بدهکاریم؟", "payables"),
    ("how much did we spend this month?", "spending"),
    ("این ماه چقدر خرج کردم؟", "spending"),
    ("بودجه چقدر مونده؟", "budget"),
    ("how's my budget looking?", "budget"),
    ("¿Cuánto dinero tenemos?", "cash"),
    ("¿Quién nos debe?", "receivables"),
    ("¿Qué debemos?", "payables"),
    ("¿Cuánto gastamos este mes?", "spending"),
    ("كم لدينا من المال؟", "cash"),
    ("من يدين لنا؟", "receivables"),
    ("ماذا علينا؟", "payables"),
    ("كم أنفقنا هذا الشهر؟", "spending"),
    # the forecast is about the future by nature; the books answer it too
    ("پیش‌بینی نقدینگی ماه بعد", "forecast"),
    ("will we have enough cash?", "forecast"),
    ("cash forecast", "forecast"),
    ("کی پول کم میاریم؟", "forecast"),
    ("previsión de caja", "forecast"),
    ("توقعات السيولة", "forecast"),
    # the categories themselves, even with a word for which ones (scenario AY2)
    ("چه دسته‌بندی‌هایی برای خرج داری؟", "categories"),
    ("what spending categories do I have?", "categories"),
    ("what are my expense categories?", "categories"),
    ("¿qué categorías de gasto tengo?", "categories"),
    ("موجودی نقد و بانک", "cash"),                              # one question with «و» in it (AZ4)
])
def test_n10_these_questions_are_answered_from_the_books(message, intent):
    assert match(message) == intent


@pytest.mark.parametrize("message", [
    "record 500 cash for lunch",                          # an amount: recording
    "۲۵۰ هزار تومن ناهار از موجودی کارت",                  # Persian digits too
    "how much cash will we have next month?",            # the future: the forecast
    "what if the Mellat cheque bounces? cash forecast",   # a what-if: the model runs the scenario
    "اگه چک ملت برگشت بخوره پیش‌بینی نقدینگی چی میشه؟",
    "I moved some money between the bank accounts yesterday and want to check that the bank balance is right",
    "invoice Aria for consulting",
    "bank balance, and record the rent",                  # two requests
    "موجودی رو ببین و اجاره رو ثبت کن",
    "registra el alquiler y dime cuánto dinero tenemos",
    "¿cuánto dinero tendremos el mes que viene?",
    "سجّل الإيجار من الرصيد النقدي",
    "هفته گذشته خرج ما چیا بوده و توی چه دسته‌بندی‌هایی؟",   # what was spent in them (AY2)
    "چقدر پول داریم کلا و چقدر بدهی داریم",                  # two questions: the debts went unanswered (AZ4)
    "how much cash do we have and who do we owe?",
    "¿cuánto dinero tenemos y quién nos debe?",
    "این ماه برای چه دسته‌هایی خرج کردم؟",
    "",
])
def test_n11_nothing_else_is_taken_from_the_model(message):
    assert match(message) is None


@pytest.fixture()
def no_model(monkeypatch):
    """The model must not be asked."""
    from app.api import ai_accountant as api_mod

    async def refuse(*a, **kw):
        raise AssertionError("the model was called for a question the books answer")
    monkeypatch.setattr(api_mod, "run_chat_turn", refuse)


def _seed(web):
    for body in (
        {"date": D, "description": "Capital", "lines": [{"account_code": "1110", "debit": 50_000_000, "credit": 0},
                                                         {"account_code": "3110", "debit": 0, "credit": 50_000_000}]},
        {"date": D, "description": "Taxi", "lines": [{"account_code": "6130", "debit": 400_000, "credit": 0},
                                                      {"account_code": "1110", "debit": 0, "credit": 400_000}]},
    ):
        r = web.post("/transactions", json=body)
        assert r.status_code in (200, 201), r.text


def test_n10_cash_comes_back_as_a_block_with_no_model(client, db, co, no_model):
    web = _login(client, co["cid"], co["owner"])
    _seed(web)
    r = web.post("/ai-accountant/chat", json={"message": "how much cash do we have?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["text"] == "Cash and bank today: 49,600,000 IRR."
    assert [c["name"] for c in body["tool_calls"]] == ["get_cash_position"]
    # the phone draws it as a figure, with each account
    r = web.post("/api/mobile/v1/chat", json={"message": "how much cash do we have?", "thread_id": body["session_id"]})
    assert r.status_code == 200, r.text
    figure, words = r.json()["blocks"]
    assert figure["type"] == "figure" and figure["value"] == 49_600_000 and figure["label"] == "Cash and bank"
    assert any(row["value"] == 49_600_000 for row in figure["breakdown"])
    assert words["text"] == "Cash and bank today: 49,600,000 IRR."
    # both turns are in the thread
    msgs = web.get(f"/api/mobile/v1/threads/{body['session_id']}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]


def test_n10_in_persian_with_persian_digits(client, db, co, no_model):
    web = _login(client, co["cid"], co["owner"])
    _seed(web)
    assert web.patch("/auth/preferences", json={"language": "fa"}).status_code == 200
    r = web.post("/ai-accountant/chat", json={"message": "موجودی چقدره؟"})
    assert r.status_code == 200, r.text
    assert r.json()["text"] == "موجودی نقد و بانک امروز: ۴۹,۶۰۰,۰۰۰ ریال."
    r = web.post("/ai-accountant/chat", json={"message": "این ماه چقدر خرج کردم؟"})
    assert r.json()["text"].startswith("خرج این ماه تا امروز:")


def test_n10_open_invoices_per_currency(client, db, co, no_model):
    web = _login(client, co["cid"], co["owner"])
    cust = web.post("/entities", json={"type": "client", "name": "Aria"}).json()
    for n, amt in (("S-1", 3_000_000), ("S-2", 2_000_000)):
        r = web.post("/invoices", json={"number": n, "kind": "sales", "status": "issued", "amount": amt,
                                        "issue_date": D, "due_date": D, "entity_id": cust["id"]})
        assert r.status_code == 201, r.text
    r = web.post("/ai-accountant/chat", json={"message": "who owes us?"})
    assert r.json()["text"] == "2 sales invoices are still open: 5,000,000 IRR to collect."
    r = web.post("/ai-accountant/chat", json={"message": "what do we owe?"})
    assert r.json()["text"] == "We owe nobody anything: no open supplier bill and no creditor in the books."


def test_n11_a_recording_still_goes_to_the_model(client, db, co, monkeypatch):
    from app.api import ai_accountant as api_mod
    from app.services.ai_accountant.orchestrator import ChatResult
    seen = []

    async def fake(db, **kw):
        seen.append(kw["user_message"])
        return ChatResult(session_id=kw.get("session_id") or "00000000-0000-0000-0000-000000000001", text="ok",
                          proposals=[], tool_calls=[], stop_reason="end_turn", turns=1)
    monkeypatch.setattr(api_mod, "run_chat_turn", fake)
    web = _login(client, co["cid"], co["owner"])
    web.post("/ai-accountant/chat", json={"message": "record 500 cash for lunch"})
    assert seen == ["record 500 cash for lunch"]


def test_n32_the_forecast_comes_back_as_a_chart_with_no_model(client, db, co, no_model):
    """Scenario N32: «پیش‌بینی نقدینگی» on the phone is a chart of the coming weeks and one sentence."""
    from tests.test_mobile_contract import contract_errors
    web = _login(client, co["cid"], co["owner"])
    _seed(web)
    web.put("/api/mobile/v1/me/language", json={"language": "fa"})
    r = web.post("/api/mobile/v1/chat", json={"message": "پیش‌بینی نقدینگی"})
    assert r.status_code == 200, r.text
    chart, words = r.json()["blocks"]
    assert chart["type"] == "chart" and chart["kind"] == "cash_forecast" and len(chart["points"]) == 13
    assert chart["start"]["value"] == 49_600_000                       # today's cash: 50m in, the taxi out
    assert contract_errors(chart) == []
    assert words["text"].startswith("پیش‌بینی نقدینگی ۱۳ هفتهٔ آینده: از ۴۹,۶۰۰,۰۰۰")


def test_n32_a_gregorian_company_dates_in_the_readers_language():
    from app.services.ai_accountant.blocks import display_date
    assert display_date("2026-10-05", "gregorian", "fa") == "۵ اکتبر ۲۰۲۶"
    assert display_date("2026-10-05", "gregorian", "ar") == "5 أكتوبر 2026"
    assert display_date("2026-10-05", "gregorian", "es") == "5 oct 2026"
    assert display_date("2026-10-05", "gregorian", "en") == "5 Oct 2026"
    assert display_date("2026-10-10", "jalali", "fa") == "۱۸ مهر ۱۴۰۵"


# Issue #20: the spending fast path only knows this month, so a question naming another period went
# unanswered as «خرج این ماه تا امروز: ۰ ریال» (Aban 1405 had 7,000,000). Another period is the model's.
@pytest.mark.parametrize("message", [
    "ماه گذشته چقدر خرج کردم؟",
    "ماه قبل چقدر خرج کردم؟",
    "ماه پیش چقدر خرج کردیم؟",
    "آبان چقدر خرج کردم؟",
    "آبان‌ماه چقدر خرج کردم؟",
    "مهر چقدر خرج کردیم؟",
    "دی چقدر خرج کردم؟",
    "سه ماه اخیر چقدر خرج کردم؟",
    "این فصل چقدر خرج کردم؟",
    "امسال چقدر خرج کردم؟",
    "پارسال چقدر خرج کردم؟",
    "این هفته چقدر خرج کردم؟",
    "دیروز چقدر خرج کردم؟",
    "امروز چقدر خرج کردم؟",
    "how much did I spend last month?",
    "how much did we spend in October?",
    "how much did I spend this year?",
    "how much did I spend this quarter?",
    "what did we spend over the past three months?",
    "how much did I spend yesterday?",
    "ماه قبلی چقدر خرج کردم؟",
    "ماه پیشین چقدر خرج کردم؟",
    "اخیراً چقدر خرج کردم؟",
    "تابستون چقدر خرج کردم؟",
    "تابستان چقدر خرج کردیم؟",
    "بهار چقدر خرج کردم؟",
    "پاییز چقدر خرج کردم؟",
    "زمستون چقدر خرج کردم؟",
    "تا حالا چقدر خرج کردم؟",
    "کلا چقدر خرج کردم؟",
    "از اول چقدر خرج کردم؟",
    "در مجموع چقدر خرج کردم؟",
    "how much did I spend the month before?",
    "how much did I spend recently?",
    "how much have I spent lately?",
    "how much did we spend in the summer?",
    "how much did I spend over the weekend?",
    "how much did we spend in the first half?",
    "how much have I spent in total?",
    "how much have we spent overall?",
    "how much have I spent so far?",
])
def test_issue20_spending_in_another_period_goes_to_the_model(message):
    assert match(message) is None


@pytest.mark.parametrize("message", [
    "چقدر خرج کردم؟",
    "این ماه چقدر خرج کردم؟",
    "خرج این ماه چقدره؟",
    "how much did I spend?",
    "how much did we spend this month?",
    "how much have I spent so far this month?",
    "what did we spend this month?",
    "این ماه تا الان چقدر خرج کردم؟",
    "خرجِ این ماه چقدره؟",
    "هزینه‌های این ماه چقدره؟",
])
def test_issue20_this_month_spending_still_answered_from_the_books(message):
    assert match(message) == "spending"


# "VAT payable" is a tax question, not open supplier bills: it was answered «2 supplier bills are still open: £3,000
# to pay.» with no VAT tool called (issue #64). Any tax question goes to the model, which has the VAT tools.
@pytest.mark.parametrize("message", [
    "What is my VAT payable this quarter?",
    "What is my VAT payable for this quarter?",
    "What is my VAT payable for last month?",
    "VAT payable?",
    "how much VAT is due?",
    "what VAT do we owe?",
    "VAT receivable",
    "what tax do I owe?",
    "tax payable this quarter",
    "مالیات بر ارزش افزوده چقدر بدهکاریم؟",
    "¿Cuánto IVA debemos?",
    "IVA por pagar",
    "كم ضريبة القيمة المضافة المستحقة علينا؟",
    "ماذا علينا من الضريبة؟",
    "ماذا علينا من الضرائب؟",
    "ماذا علينا للضرائب",
    "what do we owe HMRC?",
    "what do we owe the FTA?",
    "what do we owe the OTA?",
    "what do we owe the Tax Authority?",
    "¿Qué debemos a Hacienda?",
])
def test_issue64_tax_questions_go_to_the_model(message):
    assert match(message) is None
