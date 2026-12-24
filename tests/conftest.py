"""
Shared fixtures for the accounting-assistant test suite.

Uses an in-process SQLite database so tests run without Postgres.

NOTE (P2-7): SQLite lacks several PostgreSQL features used in production:
  - BIGINT type promotions (INT → BIGINT for IRR values)
  - regexp_replace / regex-based entity cleanup
  - information_schema queries
  - Full-text search, advisory locks, etc.
Consider adding a CI job with a real PostgreSQL container for integration tests.
"""
from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event

from app.core.money import json_dumps as _json_dumps
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings as _settings

# Hashing is deliberately slow in production (600k PBKDF2 rounds). The suite
# creates users constantly, so at the real work factor password hashing would
# dominate the run time. Tests that care about the work factor set it
# explicitly rather than relying on this default.
_settings.password_hash_iterations = 1_000
# Tests must never reach the network: the LLM categorization tier would
# otherwise fire on every statement upload, making runs slow and
# non-deterministic. Its own tests mock the call directly.
_settings.statement_llm_categorization = False

from app.db.base import Base
import app.models  # noqa: F401 — register all models with Base.metadata
from app.db.seed import seed_chart_if_empty, seed_payment_methods_if_empty
from app.db.session import get_db
from app.main import app
from app.models.account import Account
from app.models.entity import Entity, TransactionEntity
from app.models.transaction import Transaction, TransactionLine


# ---------------------------------------------------------------------------
# Engine & session wired to SQLite
# ---------------------------------------------------------------------------
# Default: in-memory SQLite (fast, hermetic). Set TEST_DATABASE_URL to a
# PostgreSQL URL to run the same suite against the production engine — the
# CI job "Tests on PostgreSQL" does exactly that (roadmap 2026-09 §1.12).
import os as _os

_SQLALCHEMY_TEST_URL = _os.environ.get("TEST_DATABASE_URL") or "sqlite://"
IS_SQLITE = _SQLALCHEMY_TEST_URL.startswith("sqlite")

if IS_SQLITE:
    _engine = create_engine(
        _SQLALCHEMY_TEST_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        json_serializer=_json_dumps,       # as the app's engines (amounts with pence)
    )

    @event.listens_for(_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
else:
    _engine = create_engine(_SQLALCHEMY_TEST_URL, pool_pre_ping=True, json_serializer=_json_dumps)


_TestSession = sessionmaker(bind=_engine, autoflush=False, autocommit=False)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session", autouse=True)
def _create_tables():
    Base.metadata.create_all(bind=_engine)
    if not IS_SQLITE:
        # The shared test database is bootstrapped like production, so it has
        # the append-only audit_logs trigger and RESTRICT foreign key
        # (app/db/guards.py). Test cleanup deletes whole companies, audit rows
        # included, so switch them off for the run; the ORM guard still
        # applies, and test_boot_platform_settings re-enables the trigger
        # inside a rolled-back transaction to prove it works.
        from sqlalchemy import text as _text
        with _engine.begin() as conn:
            if conn.execute(_text("SELECT 1 FROM pg_trigger WHERE tgname = 'trg_audit_logs_append_only'")).first():
                conn.execute(_text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only"))
            conn.execute(_text("ALTER TABLE audit_logs DROP CONSTRAINT IF EXISTS fk_audit_logs_company"))
    db = _TestSession()
    seed_chart_if_empty(db)
    seed_payment_methods_if_empty(db)
    db.close()
    yield
    Base.metadata.drop_all(bind=_engine)


@pytest.fixture(autouse=True)
def _no_posting_roles_left_behind():
    """A migration test's chart suggests where entries post (posting_roles):
    left in the shared database, it would move the next test's postings off
    the seeded accounts. Cleared after every test."""
    yield
    from sqlalchemy import delete

    from app.db.tenant import tenant_bypass
    from app.models.app_setting import AppSetting
    db = _TestSession()
    try:
        with tenant_bypass():
            db.execute(delete(AppSetting).where(AppSetting.key == "posting_roles"))
            db.commit()
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _reset_auth_limiters():
    """Login attempts are limited per username AND per client IP; the whole
    suite comes from one IP ('testclient'), so start every test with clean
    buckets or a run of failed-login tests would 429 the rest."""
    from sqlalchemy import delete

    from app.core import ai_runtime
    from app.models.shared_state import RateLimitEvent
    s = _TestSession()
    try:
        s.execute(delete(RateLimitEvent))
        s.commit()
    finally:
        s.close()
    # Workers-share-config polling would read the dev database from tests.
    ai_runtime.REFRESH_SECONDS = 0
    yield


@pytest.fixture(autouse=True)
def _ai_usage_to_test_db(monkeypatch):
    """The AI usage ledger writes through its own session: into the test
    database, never the dev one (app/services/ai_usage.py)."""
    from app.services import ai_usage
    monkeypatch.setattr(ai_usage, "_session_factory", lambda: _TestSession)


@pytest.fixture(autouse=True)
def _user_problems_to_test_db(monkeypatch):
    """A failed request is kept through its own session too (app/services/user_problems.py, DE2)."""
    from app.services import user_problems
    monkeypatch.setattr(user_problems, "_session_factory", lambda: _TestSession)


@pytest.fixture(autouse=True)
def _user_activity_to_test_db(monkeypatch):
    """What people do is buffered and written by a thread in production (app/services/user_activity.py, DE6);
    here nothing is written unless a test flushes, so query counts and other tests' rows stay as they were."""
    from app.services import user_activity
    monkeypatch.setattr(user_activity, "_session_factory", lambda: _TestSession)
    monkeypatch.setattr(user_activity, "AUTO_FLUSH", False)
    user_activity.reset_for_tests()
    yield
    user_activity.reset_for_tests()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """No test may open a real network connection. The OCR path used to post
    test images to the configured vision provider (with the developer's key
    from .env). The in-process TestClient and httpx.MockTransport are their
    own transports and keep working; real HTTP fails fast with ConnectError,
    which the app already handles as "backend unavailable"."""
    import httpx

    def _refuse(self, request, *a, **k):
        raise httpx.ConnectError(f"network disabled in tests: {request.url.host}", request=request)

    async def _refuse_async(self, request, *a, **k):
        raise httpx.ConnectError(f"network disabled in tests: {request.url.host}", request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _refuse)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _refuse_async)


@pytest.fixture(autouse=True)
def _no_real_ai_calls(monkeypatch):
    """No test may reach a real LLM backend: an unreachable one costs retries
    and sleeps (three chat tests took 44 s once the shared chat bucket stopped
    rate-limiting them by accident). Fail fast with the same error the app
    shows when the backend is down; tests that need a reply mock above this."""
    from app.services import ai_suggest

    async def _offline(url, payload, base, headers=None, **_kw):
        raise ai_suggest.AISuggestError("AI backend is disabled in tests.")

    monkeypatch.setattr(ai_suggest, "_post_lm_studio", _offline)


@pytest.fixture(autouse=True)
def _no_ai_review_sampling(monkeypatch):
    """The review queue keeps ~1 chat turn in 10 (app/services/ai_review.py);
    random samples would leak rows between tests. tests/test_ai_review.py
    turns it on where it tests it."""
    from app.services import ai_review
    monkeypatch.setattr(ai_review, "SAMPLE_RATE", 0.0)


@pytest.fixture()
def db() -> Generator[Session, None, None]:
    session = _TestSession()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def client(db: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient that uses the test DB session.

    We replace the app lifespan with a no-op so that the production
    PostgreSQL engine is never contacted during tests.
    """
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _noop_lifespan(_app):
        yield

    original_router_lifespan = app.router.lifespan_context
    app.router.lifespan_context = _noop_lifespan

    def _override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    app.router.lifespan_context = original_router_lifespan


class _CSRFTestClient:
    """Wraps TestClient to inject CSRF cookie + header on mutating requests."""

    _SAFE = {"GET", "HEAD", "OPTIONS"}

    def __init__(self, client: TestClient, csrf_token: str):
        self._client = client
        self._csrf = csrf_token

    def __getattr__(self, name):
        return getattr(self._client, name)

    def _inject(self, kwargs):
        headers = dict(kwargs.get("headers") or {})
        headers.setdefault("X-CSRF-Token", self._csrf)
        kwargs["headers"] = headers
        return kwargs

    def get(self, *a, **kw):      return self._client.get(*a, **kw)
    def head(self, *a, **kw):     return self._client.head(*a, **kw)
    def options(self, *a, **kw):  return self._client.options(*a, **kw)
    def post(self, *a, **kw):     return self._client.post(*a, **self._inject(kw))
    def put(self, *a, **kw):      return self._client.put(*a, **self._inject(kw))
    def patch(self, *a, **kw):    return self._client.patch(*a, **self._inject(kw))
    def delete(self, *a, **kw):   return self._client.delete(*a, **self._inject(kw))

    def request(self, method, *a, **kw):
        """Any method — e.g. a DELETE with a JSON body, which ``delete()`` can't send."""
        if method.upper() not in self._SAFE:
            kw = self._inject(kw)
        return self._client.request(method, *a, **kw)


@pytest.fixture()
def auth_client(client: TestClient) -> _CSRFTestClient:
    """TestClient with auth cookie + CSRF token so protected endpoints work."""
    from app.core.auth import CSRF_COOKIE, create_session_token, generate_csrf_token

    from app.core.config import settings

    token = create_session_token(user_id=str(uuid.uuid4()), username="testuser", is_admin=True)
    csrf = generate_csrf_token()
    client.cookies.set(settings.auth_cookie_name, token)
    client.cookies.set(CSRF_COOKIE, csrf)
    return _CSRFTestClient(client, csrf)


@pytest.fixture()
def superadmin_client(client: TestClient) -> _CSRFTestClient:
    """Platform super-admin session — needed for platform-wide settings
    (AI provider wiring) that no company role may touch."""
    from app.core.auth import CSRF_COOKIE, create_session_token, generate_csrf_token
    from app.core.config import settings

    token = create_session_token(user_id=str(uuid.uuid4()), username="superadmin", is_admin=True,
                                 is_superadmin=True)
    csrf = generate_csrf_token()
    client.cookies.set(settings.auth_cookie_name, token)
    client.cookies.set(CSRF_COOKIE, csrf)
    return _CSRFTestClient(client, csrf)


# ---------------------------------------------------------------------------
# Factory helpers
# ---------------------------------------------------------------------------
@pytest.fixture()
def make_transaction(db: Session):
    """Factory: create a balanced transaction with given lines."""

    def _factory(
        lines: list[tuple[str, int, int]],
        *,
        tx_date: date | None = None,
        description: str = "test",
        reference: str | None = None,
        entity_links: list[tuple[str, str]] | None = None,
    ) -> Transaction:
        tx = Transaction(
            date=tx_date or date(2026, 1, 15),
            description=description,
            reference=reference,
        )
        db.add(tx)
        db.flush()
        for account_code, debit, credit in lines:
            acc = db.query(Account).filter(Account.code == account_code).one()
            db.add(
                TransactionLine(
                    transaction_id=tx.id,
                    account_id=acc.id,
                    debit=debit,
                    credit=credit,
                    line_description=f"{account_code} line",
                )
            )
        if entity_links:
            for role, name in entity_links:
                etype = "employee" if role == "payee" else role
                entity = db.query(Entity).filter(Entity.name == name, Entity.type == etype).first()
                if not entity:
                    entity = Entity(name=name, type=etype)
                    db.add(entity)
                    db.flush()
                db.add(TransactionEntity(transaction_id=tx.id, entity_id=entity.id, role=role))
        db.flush()
        return tx

    return _factory


def as_statement_pages(rows_fn):
    """A test's scripted ``extract_statement_rows`` as the page-by-page reader the
    import calls (``extract_statement_pages``, scenario AJ1): one page, every row."""
    async def pages(path, content_type, *, on_page=None):
        rows = await rows_fn(path, content_type)
        if on_page is not None:
            on_page(1, 1)
        return {"rows": [{**r, "page": 1} for r in rows], "pages": 1, "pages_read": 1, "failed_pages": [], "beyond": 0}
    return pages
