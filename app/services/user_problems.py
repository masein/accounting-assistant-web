"""What went wrong for a person, kept for Nightshift's daily review (the owner, 2026-12-18, DE1–DE5).

* ``reason_of_exception`` / ``reason_of_response``: why a provider call failed, in one line for
  ``ai_usage_events.error`` — the status, the provider's host and its own words, never a key or a URL's query.
* ``record_request``: the request middleware (app/main.py) calls it for every response that failed a
  signed-in person (a 4xx other than 401, any 5xx) and every 5xx at all.
* ``record_page_errors``: the web page's own script errors (``POST /client-errors``).

Writing a problem never breaks a reply: it goes through its own session and every error is swallowed.
"""
from __future__ import annotations

import logging
import random
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

KEEP_DAYS = 30
PRUNE_PROBABILITY = 0.01
MAX_DETAIL = 300

# Request paths no person meets: the probes, the metrics scraper, the desk's own door, the static files, the
# page-error report itself (a failing report must not report itself).
_QUIET = ("/health", "/metrics", "/desk/", "/static/", "/client-errors", "/favicon", "/robots.txt",
          "/service-worker", "/manifest")

_URL = re.compile(r"https?://[^\s'\"<>]+")
_SECRET = re.compile(
    r"\b(?:sk|pk|rk|tpsg|AIza|xox[bpas]|ghp|gho)[-_A-Za-z0-9*.]{6,}"   # provider key shapes, masked ones too
    r"|\b[A-Za-z0-9_\-*.]{32,}"                                          # any long token
    r"|(?i:bearer)\s+\S+")
_ASSIGNED = re.compile(r"(?i)\b(api[_-]?key|key|token|secret|password|authorization)\s*[=:]\s*(?:bearer\s+)?\S+")

_STATUS_HINT = {401: "the API key was rejected", 402: "the provider account is out of credit",
                403: "the key may not use this model", 404: "wrong address or model",
                408: "the provider timed out", 429: "rate limited", 500: "the provider failed",
                502: "the provider failed", 503: "the provider is down", 504: "the provider timed out"}


def _session_factory():
    from app.db.session import SessionLocal
    return SessionLocal


def scrub(text: Any, limit: int = 200) -> str:
    """One line, short, with URLs cut to their host and anything that looks like a key hidden."""
    s = str(text or "")
    s = _URL.sub(lambda m: urlsplit(m.group()).netloc or "a URL", s)
    s = _ASSIGNED.sub(lambda m: f"{m.group(1)}=[hidden]", s)
    s = _SECRET.sub("[hidden]", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _host(url: Any) -> str:
    try:
        return urlsplit(str(url)).netloc or "the provider"
    except Exception:  # noqa: BLE001
        return "the provider"


def _provider_words(response) -> str:
    try:
        body = response.json()
        err = body.get("error") if isinstance(body, dict) else None
        if isinstance(err, dict):
            return str(err.get("message") or err.get("code") or "")
        if isinstance(err, str):
            return err
        if isinstance(body, dict):
            return str(body.get("message") or body.get("detail") or "")
    except Exception:  # noqa: BLE001
        pass
    try:
        return response.text[:300]
    except Exception:  # noqa: BLE001
        return ""


def reason_of_response(response) -> str:
    """A provider's non-200 answer: "HTTP 401 from api.metisai.ir (the API key was rejected): Invalid key"."""
    status = getattr(response, "status_code", None)
    host = _host(getattr(getattr(response, "request", None), "url", ""))
    hint = _STATUS_HINT.get(status) or ("the provider failed" if (status or 0) >= 500 else "")
    words = scrub(_provider_words(response), 120)
    line = f"HTTP {status} from {host}" + (f" ({hint})" if hint else "") + (f": {words}" if words else "")
    return scrub(line, MAX_DETAIL)


def reason_of_exception(exc: BaseException) -> str:
    """Why a call raised: an HTTP error answer, a timeout, no connection, or the exception's own words."""
    try:
        import httpx
        if isinstance(exc, httpx.HTTPStatusError):
            return reason_of_response(exc.response)
        if isinstance(exc, httpx.TimeoutException):
            return scrub(f"timeout talking to {_host(getattr(exc.request, 'url', ''))}", MAX_DETAIL)
        if isinstance(exc, httpx.ConnectError):
            return scrub(f"can't connect to {_host(getattr(exc.request, 'url', ''))}: {exc}", MAX_DETAIL)
    except (ImportError, RuntimeError):     # httpx's .request raises RuntimeError when it has none
        pass
    status = getattr(exc, "status_code", None)            # the Anthropic SDK's errors carry one
    if isinstance(status, int):
        hint = _STATUS_HINT.get(status, "")
        words = scrub(getattr(exc, "message", None) or exc, 120)
        return scrub(f"HTTP {status} from {type(exc).__module__.split('.')[0]}" + (f" ({hint})" if hint else "")
                     + (f": {words}" if words else ""), MAX_DETAIL)
    return scrub(f"{type(exc).__name__}: {exc}", MAX_DETAIL)


def channel_of(path: str) -> str:
    if path.startswith("/api/mobile/"):
        return "phone"
    if path.startswith(("/bots/", "/api/bots/", "/telegram", "/bale")):
        return "bot"
    return "web"


def worth_keeping(method: str, path: str, status: int, signed_in: bool) -> bool:
    """A 5xx always; a 4xx (not 401: a session that ran out) only for a signed-in person, so scanners'
    404s stay out; never the probes, the desk or the page-error report."""
    if method in ("HEAD", "OPTIONS") or path.startswith(_QUIET) or status < 400:
        return False
    if status >= 500:
        return True
    return signed_in and status != 401


def kind_of(status: int, error_code: str | None) -> str:
    if error_code == "ai_unavailable":
        return "ai_unavailable"
    return "server_error" if status >= 500 else "refused"


def _write(rows: list[dict[str, Any]]) -> None:
    from app.models.user_problem import UserProblem
    try:
        s = _session_factory()()
        try:
            for r in rows:
                s.add(UserProblem(**r))
            if random.random() < PRUNE_PROBABILITY:
                cutoff = datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)
                s.query(UserProblem).filter(UserProblem.created_at < cutoff).delete(synchronize_session=False)
            s.commit()
        finally:
            s.close()
    except Exception:  # noqa: BLE001 — keeping a problem must never become one
        logger.warning("could not keep a user problem", exc_info=True)


def _uuid(v):
    import uuid
    try:
        return uuid.UUID(str(v)) if v else None
    except (TypeError, ValueError):
        return None


def record_request(*, method: str, path: str, status: int, user=None, request_id: str | None = None,
                   error_code: str | None = None, error_reason: str | None = None) -> None:
    """One failed request (the middleware has already decided it is worth keeping)."""
    from app.core.observability import route_label
    detail = ", ".join(x for x in (error_code, error_reason) if x) or None
    _write([{
        "company_id": _uuid(getattr(user, "company_id", None)),
        "user_id": (str(getattr(user, "user_id", "") or "")[:64] or None),
        "username": (getattr(user, "username", None) or None),
        "kind": kind_of(status, error_code), "channel": channel_of(path), "method": method[:8],
        "path": path[:200], "route": route_label(method, path)[:200], "status": int(status),
        "detail": scrub(detail, MAX_DETAIL) if detail else None, "request_id": (request_id or None),
    }])


def record_page_errors(user, errors: list[dict[str, Any]], *, request_id: str | None = None) -> int:
    """The web page's script errors, as the page reports them (a few at a time)."""
    rows = []
    for e in errors:
        src = str(e.get("source") or "")
        if "://" in src:                    # the script's file name, not its address: 09-invoices.js
            parts = urlsplit(src)
            src = parts.path.rsplit("/", 1)[-1] or parts.netloc
        where = scrub(src, 80)
        line = e.get("line")
        detail = scrub(e.get("message") or "", 200) + (f" ({where}:{line})" if where and line else
                                                       f" ({where})" if where else "")
        rows.append({
            "company_id": _uuid(getattr(user, "company_id", None)),
            "user_id": str(user.user_id)[:64], "username": user.username or None,
            "kind": "page_error", "channel": "web", "method": "JS",
            "path": scrub(e.get("page") or "", 200) or None, "route": None, "status": None,
            "detail": scrub(detail, MAX_DETAIL) or None, "request_id": request_id,
        })
    if rows:
        _write(rows)
    return len(rows)
