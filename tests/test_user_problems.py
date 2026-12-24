"""What went wrong for each person, kept for Nightshift's daily review (the owner, 2026-12-18, scenarios DE1–DE5).

Metis rejected production's key for eleven days (DD) and the only trace was a question with no reply. Now a
provider call keeps why it failed, every request that failed a person is kept with who and where, the web page
reports its own script errors, and the desk can write first to tell a person their problem is fixed.
"""
from __future__ import annotations

import asyncio
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.db.tenant import use_company
from app.models.ai_usage import AIUsageEvent
from app.models.support import SupportMessage
from app.models.user_problem import UserProblem
from app.services import support_desk as S
from app.services import user_problems as P
from app.services.ai_accountant.anthropic_client import AIAccountantError
from app.services.ai_usage import metered_llm
from tests.test_ai_guardrails import _login, co  # noqa: F401  (fixture)

METIS = "https://api.metisai.ir/openai/v1/chat/completions"


def _problems(db, **where) -> list[UserProblem]:
    db.expire_all()
    rows = db.execute(select(UserProblem).order_by(UserProblem.created_at)).scalars().all()
    return [r for r in rows if all(getattr(r, k) == v for k, v in where.items())]


def _usage(db, model) -> list[AIUsageEvent]:
    """The calls a test made: each uses a model name of its own (the test database outlives a test, and rows
    written in the same second don't sort)."""
    db.expire_all()
    return db.execute(select(AIUsageEvent).where(AIUsageEvent.model == model)).scalars().all()


def _model() -> str:
    return f"gpt-test-{uuid.uuid4().hex[:8]}"


# ─── DE1. Why an AI call failed ──────────────────────────────────────────────────────────────

def test_de1_a_rejected_key_is_kept_with_its_reason_and_never_the_key(db):
    answer = httpx.Response(401, json={"error": {"message": "Incorrect API key provided: tpsg-AbCdEf0123456789xyz"}},
                            request=httpx.Request("POST", METIS + "?key=sk-live-0123456789abcdef"))

    model = _model()

    async def call():
        async with metered_llm("metis", model, "chat", check=False) as meter:
            meter.saw(answer)
    asyncio.run(call())
    [row] = _usage(db, model)
    assert row.outcome == "error" and row.provider == "metis"
    assert row.error.startswith("HTTP 401 from api.metisai.ir (the API key was rejected): Incorrect API key")
    assert "tpsg-" not in row.error and "sk-live" not in row.error and "?key" not in row.error
    assert "[hidden]" in row.error


def test_de1_a_call_that_raises_says_why(db):
    def error_of(exc):
        model = _model()

        async def call():
            with pytest.raises(type(exc)):
                async with metered_llm("metis", model, "chat", check=False):
                    raise exc
        asyncio.run(call())
        [row] = _usage(db, model)
        assert row.outcome == "error"
        return row.error
    assert error_of(httpx.ConnectError("Name or service not known", request=httpx.Request("POST", METIS))) == \
        "can't connect to api.metisai.ir: Name or service not known"
    assert error_of(httpx.HTTPStatusError(
        "402", request=httpx.Request("POST", METIS),
        response=httpx.Response(402, json={"error": {"message": "Insufficient credit, please top up"}},
                                request=httpx.Request("POST", METIS)))) == \
        "HTTP 402 from api.metisai.ir (the provider account is out of credit): Insufficient credit, please top up"
    assert error_of(httpx.ReadTimeout("slow", request=httpx.Request("POST", METIS))) == \
        "timeout talking to api.metisai.ir"


def test_de1_a_call_that_answered_has_no_error(db):
    from app.services.ai_usage import Usage

    model = _model()

    async def call():
        async with metered_llm("metis", model, "chat", check=False) as meter:
            meter.saw(httpx.Response(200, json={}, request=httpx.Request("POST", METIS)))
            meter.ok(Usage(input_tokens=10, output_tokens=2))
    asyncio.run(call())
    [row] = _usage(db, model)
    assert row.outcome == "ok" and row.error is None


def test_de1_scrub_hides_keys_and_queries():
    assert P.scrub("GET https://x.example/v1?key=AIzaSyA0123456789abcdefghij failed") == "GET x.example failed"
    assert P.scrub("Authorization: Bearer abc.def.ghi") == "Authorization=[hidden]"
    assert P.scrub("api_key=12345 then token: zzz") == "api_key=[hidden] then token=[hidden]"
    long = P.scrub("the provider said no " * 40, 50)
    assert long.endswith("…") and len(long) == 50


# ─── DE2. A request that failed a person ─────────────────────────────────────────────────────

def test_de2_a_refused_request_is_kept_with_who_and_where(client, db, co):
    api = _login(client, co["cid"], co["accountant"])
    missing = uuid.uuid4()
    r = api.get(f"/transactions/{missing}")
    assert r.status_code == 404
    rows = _problems(db, user_id=str(co["accountant"].id))
    assert len(rows) == 1
    p = rows[0]
    assert (p.kind, p.channel, p.method, p.status) == ("refused", "web", "GET", 404)
    assert p.path == f"/transactions/{missing}" and p.route == "/transactions/{transaction_id}"
    assert str(p.company_id) == co["cid"] and p.username == co["accountant"].username and p.request_id


def test_de2_nobody_signed_in_and_401s_are_not_kept(client, db):
    client.cookies.clear()
    missing, scan = f"/transactions/{uuid.uuid4()}", f"/wp-admin-{uuid.uuid4().hex[:6]}.php"
    assert client.get(missing).status_code in (401, 403)
    assert client.get(scan).status_code in (401, 404)
    assert _problems(db, path=missing) == [] and _problems(db, path=scan) == []


def test_de2_a_server_error_is_kept(client, db, co, monkeypatch):
    from app.api import support

    def broken(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(support.S, "conversation", broken)
    api = _login(client, co["cid"], co["owner"])
    with pytest.raises(RuntimeError):
        api.get("/support")
    p = _problems(db, user_id=str(co["owner"].id))[-1]
    assert (p.kind, p.status, p.path) == ("server_error", 500, "/support")


def test_de2_the_assistant_that_couldnt_answer_says_why(client, db, co, monkeypatch):
    from app.api import ai_accountant

    async def rejected(*a, **k):
        raise AIAccountantError("OpenAI-shape provider rejected the API key (401). The key comes from the server's "
                                "environment (METIS_API_KEY): put a new one there and restart the app.")
    monkeypatch.setattr(ai_accountant, "run_chat_turn", rejected)
    r = _login(client, co["cid"], co["owner"]).post("/ai-accountant/chat", json={"message": "what is my cash?"})
    assert r.status_code == 502 and r.headers["x-error-reason"] == "key_rejected"
    [p] = _problems(db, user_id=str(co["owner"].id))
    assert (p.kind, p.method, p.status, p.detail) == ("ai_unavailable", "POST", 502, "ai_unavailable, key_rejected")


def test_de2_the_phone_is_its_own_channel():
    assert P.channel_of("/api/mobile/v1/chat/turns") == "phone"
    assert P.channel_of("/invoices") == "web"
    assert not P.worth_keeping("GET", "/desk/pending", 404, False)
    assert not P.worth_keeping("POST", "/client-errors", 422, True)
    assert not P.worth_keeping("GET", "/invoices", 401, True)
    assert P.worth_keeping("GET", "/anything", 503, False)


def test_de2_keeping_a_problem_never_breaks_the_reply(client, db, co, monkeypatch):
    def broken_db():
        raise RuntimeError("the database is gone")
    monkeypatch.setattr(P, "_session_factory", broken_db)
    api = _login(client, co["cid"], co["accountant"])
    assert api.get(f"/transactions/{uuid.uuid4()}").status_code == 404


# ─── DE3. The page's own script errors ───────────────────────────────────────────────────────

def test_de3_a_page_error_is_kept(client, db, co):
    api = _login(client, co["cid"], co["cfo"])
    r = api.post("/client-errors", json={"errors": [
        {"message": "TypeError: Cannot read properties of undefined (reading 'lines')",
         "source": "https://app.example/static/js/09-invoices.js?v=abc", "line": 812, "page": "#/invoices"}]})
    assert r.status_code == 202 and r.json() == {"kept": 1}
    [p] = _problems(db, kind="page_error", user_id=str(co["cfo"].id))
    assert (p.channel, p.method, p.path, p.status) == ("web", "JS", "#/invoices", None)
    assert p.detail == "TypeError: Cannot read properties of undefined (reading 'lines') (09-invoices.js:812)"


def test_de3_limits(client, db, co, monkeypatch):
    from app.api import client_errors
    api = _login(client, co["cid"], co["owner"])
    one = {"message": "ReferenceError: x is not defined", "page": "#/ledger"}
    assert api.post("/client-errors", json={"errors": [one] * 6}).status_code == 422
    assert api.post("/client-errors", json={"errors": []}).status_code == 422
    monkeypatch.setattr(client_errors, "PER_TEN_MINUTES", 2)
    kept = [api.post("/client-errors", json={"errors": [one]}).json()["kept"] for _ in range(3)]
    assert kept == [1, 1, 0]
    client.cookies.clear()
    assert client.post("/client-errors", json={"errors": [one]}).status_code in (401, 403)


def test_de3_the_page_reports_its_errors():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "01-core.js").read_text(encoding="utf-8")
    assert "rawFetch('/client-errors'" in js and "unhandledrejection" in js and "_pageErrorsSent >= 10" in js


# ─── DE5. The desk writes first ──────────────────────────────────────────────────────────────

@pytest.fixture()
def desk(db):
    key = S.new_desk_key(db)
    db.commit()
    yield {"Authorization": f"Bearer {key}"}
    S.turn_off(db)
    db.commit()


def test_de5_the_desk_tells_a_person_their_problem_is_fixed(client, db, co, desk):
    who = co["accountant"]
    r = client.post("/desk/notify", headers=desk,
                    json={"user_id": str(who.id), "text": "The invoice page that failed for you yesterday works now."})
    assert r.status_code == 201, r.text
    assert r.json()["message"]["author"] == "desk"
    conv = _login(client, co["cid"], who).get("/support").json()
    assert [m["text"] for m in conv["messages"]] == ["The invoice page that failed for you yesterday works now."]
    assert conv["unread"] == 1
    with use_company(co["cid"]):
        assert db.execute(select(SupportMessage)).scalars().one().thread_id is not None
    # a second note goes to the same conversation
    client.cookies.clear()
    assert client.post("/desk/notify", headers=desk, json={"user_id": str(who.id), "text": "And the PDF."}).status_code == 201
    assert len(_login(client, co["cid"], who).get("/support").json()["messages"]) == 2


def test_de5_only_the_desk_and_only_a_real_person(client, db, co, desk):
    client.cookies.clear()
    body = {"user_id": str(co["owner"].id), "text": "fixed"}
    assert client.post("/desk/notify", json=body).status_code == 404
    assert client.post("/desk/notify", json=body, headers={"Authorization": "Bearer nope"}).status_code == 404
    assert client.post("/desk/notify", headers=desk, json={"user_id": str(uuid.uuid4()), "text": "x"}).status_code == 422
    assert client.post("/desk/notify", headers=desk, json={"user_id": "not-a-uuid", "text": "x"}).status_code == 422
