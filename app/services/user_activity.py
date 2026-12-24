"""What each person did, kept for Nightshift's daily review and Shadow's customer reports (the owner, 2026-12-24,
DE6–DE9).

* ``note_request``: the request middleware (app/main.py) calls it for every request a signed-in person makes,
  after the reply is ready. It only appends to a buffer: no database work in the request.
* ``note_view``: a page the web app opened (``POST /activity/view``).
* ``flush``: writes the buffer in one batch, through its own session. A daemon thread calls it every
  ``FLUSH_EVERY_S`` seconds, and the app's shutdown once more. Rows older than ``KEEP_DAYS`` are pruned hourly.

Keeping activity never breaks a reply: every error is swallowed, and past ``MAX_BUFFER`` rows (the database
away for a while) new ones are dropped and counted instead of growing without end.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

logger = logging.getLogger(__name__)

KEEP_DAYS = 30
FLUSH_EVERY_S = 5.0
PRUNE_EVERY_S = 3600.0
MAX_BUFFER = 20_000
AUTO_FLUSH = True               # the test suite writes with flush() itself (tests/conftest.py)

# Requests that aren't a person's: the probes, the metrics scraper, the desk's own door, the static files, the
# page-error report (kept as a problem) and the page-view report (kept as a view).
_QUIET = ("/health", "/metrics", "/desk/", "/static/", "/client-errors", "/activity/", "/favicon", "/robots.txt",
          "/service-worker", "/manifest")
# Polls the page makes on its own (the bell every 90s, support every 5-60s): kept, as background, since they
# show a page was open, but never counted as something the person did.
BACKGROUND = {("GET", "/notifications/feed"), ("GET", "/support"), ("GET", "/api/mobile/v1/support")}
_PAGE = re.compile(r"^[A-Za-z0-9_\-/.:]{1,80}$")

_buf: list[dict[str, Any]] = []
_lock = threading.Lock()
_thread_pid: int | None = None
_last_prune: float | None = None    # never yet in this process: the first write prunes
dropped = 0


def _session_factory():
    from app.db.session import SessionLocal
    return SessionLocal


def _enabled() -> bool:
    try:
        from app.core.config import settings
        return bool(getattr(settings, "activity_log", True))
    except Exception:  # noqa: BLE001
        return True


def clean_page(page: Any) -> str | None:
    """The web app's page name ("invoices", "#invoices", "reports/balance-sheet"), or None: never free text."""
    p = str(page or "").strip().lstrip("#").split("?", 1)[0].strip("/")
    return p if _PAGE.match(p) else None


def _uuid(v):
    try:
        return uuid.UUID(str(v)) if v else None
    except (TypeError, ValueError):
        return None


def _who(user) -> dict[str, Any] | None:
    uid = str(getattr(user, "user_id", "") or "")[:64]
    if not uid:
        return None
    return {"user_id": uid, "username": (getattr(user, "username", None) or None),
            "company_id": _uuid(getattr(user, "company_id", None))}


def _keep(row: dict[str, Any]) -> None:
    global dropped
    with _lock:
        if len(_buf) >= MAX_BUFFER:
            dropped += 1
            return
        _buf.append(row)
    if AUTO_FLUSH:
        _ensure_thread()


def worth_keeping(method: str, path: str, signed_in: bool) -> bool:
    return signed_in and method not in ("HEAD", "OPTIONS") and not path.startswith(_QUIET)


def note_request(*, method: str, path: str, status: int, ms: int, user, page: Any = None,
                 api_key: bool = False, request_id: str | None = None) -> None:
    """One request a signed-in person made (the middleware already checked ``worth_keeping``)."""
    try:
        if not _enabled():
            return
        who = _who(user)
        if who is None:
            return
        from app.core.observability import route_label
        from app.services.user_problems import channel_of
        route = route_label(method, path)[:200]
        _keep({**who, "created_at": datetime.now(timezone.utc), "kind": "request",
               "channel": "api" if api_key else channel_of(path), "method": method[:8], "path": path[:200],
               "route": route, "page": clean_page(page), "status": int(status), "ms": max(0, int(ms)),
               "background": (method, route) in BACKGROUND, "request_id": request_id or None})
    except Exception:  # noqa: BLE001 — keeping activity must never become a problem
        logger.warning("could not keep a request's activity", exc_info=True)


def note_view(user, page: Any, *, request_id: str | None = None) -> bool:
    """A page the web app opened. False when the page name isn't one (nothing kept)."""
    try:
        if not _enabled():
            return False
        who, p = _who(user), clean_page(page)
        if who is None or p is None:
            return False
        _keep({**who, "created_at": datetime.now(timezone.utc), "kind": "view", "channel": "web", "method": None,
               "path": None, "route": None, "page": p, "status": None, "ms": None, "background": False,
               "request_id": request_id or None})
        return True
    except Exception:  # noqa: BLE001
        logger.warning("could not keep a page view", exc_info=True)
        return False


def pending() -> int:
    with _lock:
        return len(_buf)


def flush() -> int:
    """Write what's buffered, in one batch; returns how many rows were written."""
    global dropped, _last_prune
    with _lock:
        rows = _buf[:]
        _buf.clear()
        lost, dropped = dropped, 0
    if lost:
        logger.warning("user activity: %s rows dropped while the buffer was full", lost)
    # monotonic time counts from the machine's boot, so "never" can't be 0.0: a machine up for less than an
    # hour would never prune
    prune = _last_prune is None or time.monotonic() - _last_prune >= PRUNE_EVERY_S
    if not rows and not prune:
        return 0
    from app.models.user_activity import UserActivity
    try:
        s = _session_factory()()
        try:
            s.add_all([UserActivity(**r) for r in rows])
            if prune:
                cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
                s.query(UserActivity).filter(UserActivity.created_at < cutoff).delete(synchronize_session=False)
            s.commit()
            if prune:
                _last_prune = time.monotonic()
            return len(rows)
        finally:
            s.close()
    except Exception:  # noqa: BLE001
        logger.warning("could not write %s rows of user activity", len(rows), exc_info=True)
        return 0


def _loop() -> None:
    while True:
        time.sleep(FLUSH_EVERY_S)
        flush()


def _ensure_thread() -> None:
    """One flusher per process, started on the first row (after a worker forks, not before)."""
    global _thread_pid
    if _thread_pid == os.getpid():
        return
    with _lock:
        if _thread_pid == os.getpid():
            return
        _thread_pid = os.getpid()
    threading.Thread(target=_loop, name="user-activity-flush", daemon=True).start()


def reset_for_tests() -> None:
    global dropped, _last_prune
    with _lock:
        _buf.clear()
    dropped, _last_prune = 0, None
