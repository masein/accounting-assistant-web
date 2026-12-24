"""What each person did, kept for Nightshift's daily review (the owner, 2026-12-24, scenarios DE6–DE9).

Asked what a customer did on a day with eight logins, Nightshift could only say "nothing saved": the audit log
keeps logins and saves, and user_problems what went wrong, but a person who only looked around left no trace.
Now every request a signed-in person makes and every page the web app opens is kept, written in batches.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from app.models.user_activity import UserActivity
from app.services import user_activity as A
from tests.test_ai_guardrails import _login, co  # noqa: F401  (fixture)

JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"


def _activity(db, **where) -> list[UserActivity]:
    A.flush()
    db.expire_all()
    rows = db.execute(select(UserActivity).order_by(UserActivity.created_at)).scalars().all()
    return [r for r in rows if all(getattr(r, k) == v for k, v in where.items())]


# ─── DE6. Every request a person makes ───────────────────────────────────────────────────────

def test_de6_a_request_is_kept_with_who_where_and_the_page_it_came_from(client, db, co):
    api = _login(client, co["cid"], co["accountant"])
    missing = uuid.uuid4()
    before = datetime.now(timezone.utc)
    assert api.get(f"/transactions/{missing}?q=secret-search", headers={"X-Page": "ledger"}).status_code == 404
    assert api.get("/entities", headers={"X-Page": "#entities"}).status_code == 200
    assert A.pending() == 2                                      # buffered: nothing written in the request
    rows = _activity(db, user_id=str(co["accountant"].id))
    assert [(r.kind, r.channel, r.method, r.route, r.page, r.status) for r in rows] == [
        ("request", "web", "GET", "/transactions/{transaction_id}", "ledger", 404),
        ("request", "web", "GET", "/entities", "entities", 200)]
    first = rows[0]
    assert first.path == f"/transactions/{missing}"            # never the query
    assert str(first.company_id) == co["cid"] and first.username == co["accountant"].username
    assert first.ms is not None and first.ms >= 0 and first.request_id and not first.background
    assert first.created_at.replace(tzinfo=first.created_at.tzinfo or timezone.utc) >= before - timedelta(seconds=1)
    assert A.pending() == 0


def test_de6_nobody_signed_in_the_probes_and_the_desk_are_not_kept(client, db):
    client.cookies.clear()
    assert client.get("/entities").status_code in (401, 403)
    client.get("/health")
    assert A.pending() == 0
    assert not A.worth_keeping("GET", "/desk/pending", True)
    assert not A.worth_keeping("GET", "/static/js/01-core.js", True)
    assert not A.worth_keeping("POST", "/client-errors", True)
    assert not A.worth_keeping("OPTIONS", "/entities", True)
    assert A.worth_keeping("GET", "/entities", True)


def test_de6_the_bell_and_supports_polls_are_background(client, db, co):
    api = _login(client, co["cid"], co["owner"])
    api.get("/notifications/feed", headers={"X-Page": "dashboard"})
    api.get("/support")
    rows = _activity(db, user_id=str(co["owner"].id))
    assert {(r.route, r.background) for r in rows} == {("/notifications/feed", True), ("/support", True)}


def test_de6_a_failed_request_is_kept_too(client, db, co, monkeypatch):
    import pytest
    from app.api import support

    def broken(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(support.S, "conversation", broken)
    api = _login(client, co["cid"], co["cfo"])
    with pytest.raises(RuntimeError):
        api.get("/support")
    [r] = _activity(db, user_id=str(co["cfo"].id))
    assert (r.route, r.status) == ("/support", 500)


def test_de6_a_page_header_is_a_page_name_or_nothing():
    assert A.clean_page("#reports/balance-sheet?x=1") == "reports/balance-sheet"
    assert A.clean_page("invoices") == "invoices"
    for junk in ("", None, "<script>", "a b", "x" * 81, "صفحه"):
        assert A.clean_page(junk) is None, junk


def test_de6_off_keeps_nothing(client, db, co, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "activity_log", False)
    _login(client, co["cid"], co["owner"]).get("/entities")
    assert A.pending() == 0


def test_de6_keeping_activity_never_breaks_the_reply(client, db, co, monkeypatch):
    def broken_db():
        raise RuntimeError("the database is gone")
    monkeypatch.setattr(A, "_session_factory", broken_db)
    api = _login(client, co["cid"], co["accountant"])
    assert api.get("/entities").status_code == 200
    assert A.flush() == 0                                       # swallowed, logged
    monkeypatch.setattr(A, "MAX_BUFFER", 1)
    api.get("/entities")
    api.get("/entities")
    assert A.pending() == 1 and A.dropped == 1                 # full: dropped and counted, never grown


# ─── DE7. The pages the web app opens ────────────────────────────────────────────────────────

def test_de7_a_page_view_is_kept(client, db, co):
    api = _login(client, co["cid"], co["cfo"])
    assert api.post("/activity/view", json={"page": "cfo"}).status_code == 204
    assert api.post("/activity/view", json={"page": "not a page!"}).status_code == 204       # nothing kept
    rows = _activity(db, user_id=str(co["cfo"].id))
    assert [(r.kind, r.page, r.route, r.method) for r in rows] == [("view", "cfo", None, None)]   # not as a request


def test_de7_limits(client, db, co, monkeypatch):
    from app.api import activity
    monkeypatch.setattr(activity, "PER_TEN_MINUTES", 2)
    monkeypatch.setattr(activity, "_counts", {})
    api = _login(client, co["cid"], co["owner"])
    for p in ("dashboard", "invoices", "ledger"):
        api.post("/activity/view", json={"page": p})
    assert [r.page for r in _activity(db, user_id=str(co["owner"].id))] == ["dashboard", "invoices"]
    assert api.post("/activity/view", json={"page": "x" * 121}).status_code == 422
    client.cookies.clear()
    assert client.post("/activity/view", json={"page": "dashboard"}).status_code in (401, 403)


def test_de7_the_web_app_says_its_page():
    core = (JS / "01-core.js").read_text(encoding="utf-8")
    ui = (JS / "03-ui.js").read_text(encoding="utf-8")
    assert "opts.headers.set('X-Page', page)" in core and "opts.headers['X-Page'] = page" in core
    assert "rawFetch('/activity/view'" in core and "function notePageView(page)" in core
    assert "notePageView(requested)" in ui


# ─── DE8. Written in batches ─────────────────────────────────────────────────────────────────

def test_de8_the_flusher_starts_once_per_process(monkeypatch):
    started = []
    monkeypatch.setattr(A, "_thread_pid", None)
    monkeypatch.setattr(A.threading, "Thread", lambda **kw: type("T", (), {"start": lambda self: started.append(kw)})())
    A._ensure_thread()
    A._ensure_thread()
    assert len(started) == 1 and started[0]["daemon"] and started[0]["target"] is A._loop


# ─── DE9. Kept for a month ───────────────────────────────────────────────────────────────────

def test_de9_old_activity_is_pruned(db, monkeypatch):
    uid = f"old-{uuid.uuid4().hex[:8]}"
    db.add(UserActivity(created_at=datetime.now(timezone.utc) - timedelta(days=A.KEEP_DAYS + 1), user_id=uid,
                        kind="view", channel="web", page="dashboard"))
    db.commit()
    monkeypatch.setattr(A, "_last_prune", None)            # a process that never pruned
    A.note_view(type("U", (), {"user_id": uid, "username": "u", "company_id": None})(), "invoices")
    assert A.flush() == 1
    db.expire_all()
    assert [r.page for r in db.execute(select(UserActivity).where(UserActivity.user_id == uid)).scalars()] == [
        "invoices"]
    # ...and then not again within the hour, however long the machine has been up
    db.add(UserActivity(created_at=datetime.now(timezone.utc) - timedelta(days=A.KEEP_DAYS + 1), user_id=uid,
                        kind="view", channel="web", page="ledger"))
    db.commit()
    monkeypatch.setattr(A.time, "monotonic", lambda: 10.0)          # a machine booted ten seconds ago
    monkeypatch.setattr(A, "_last_prune", 5.0)
    A.note_view(type("U", (), {"user_id": uid, "username": "u", "company_id": None})(), "cfo")
    A.flush()
    db.expire_all()
    assert sorted(r.page for r in db.execute(select(UserActivity).where(UserActivity.user_id == uid)).scalars()) == [
        "cfo", "invoices", "ledger"]
