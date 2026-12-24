"""The pages a person opens in the web app, kept for Nightshift's daily review (the owner, 2026-12-24, DE7).

The requests a page makes say what it loaded; a page served from what the browser already had makes none. The
web app reports each page it shows (``POST /activity/view``), and it goes to ``user_activity`` as a ``view``.
"""
from __future__ import annotations

import threading
import time

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.core.auth import SessionUser, get_current_user

router = APIRouter(prefix="/activity", tags=["support"], include_in_schema=False)

PER_TEN_MINUTES = 300           # views one person's pages may report in ten minutes; the rest are dropped
_counts: dict[str, list[float]] = {}
_lock = threading.Lock()


class PageView(BaseModel):
    page: str = Field(..., min_length=1, max_length=120)


def _allowed(user_id: str) -> bool:
    now = time.monotonic()
    with _lock:
        if len(_counts) > 10_000:
            _counts.clear()
        recent = [t for t in _counts.get(user_id, []) if now - t < 600]
        if len(recent) >= PER_TEN_MINUTES:
            _counts[user_id] = recent
            return False
        recent.append(now)
        _counts[user_id] = recent
        return True


@router.post("/view", status_code=204)
def page_view(payload: PageView, user: SessionUser = Depends(get_current_user)) -> Response:
    from app.core.observability import current_request_id
    from app.services import user_activity
    if _allowed(str(user.user_id)):
        user_activity.note_view(user, payload.page, request_id=current_request_id())
    return Response(status_code=204)
