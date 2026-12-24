"""The web page's own script errors, kept for Nightshift's daily review (the owner, 2026-12-18, DE3).

The page already kept its last errors to send with a support message (01-core.js, DA1); a person who never
writes to support left no trace of a page that broke under them. Now the page reports them as they happen, a few
at a time (``POST /client-errors``), and they go to ``user_problems`` with the failed requests.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import SessionUser, get_current_user
from app.db.session import get_db

router = APIRouter(prefix="/client-errors", tags=["support"], include_in_schema=False)

PER_TEN_MINUTES = 20        # reports a person's pages may send in ten minutes; the rest are dropped


class PageError(BaseModel):
    message: str = Field("", max_length=500)
    source: str = Field("", max_length=300)        # the script's file
    line: int | None = Field(None, ge=0, le=10_000_000)
    page: str = Field("", max_length=300)          # the page's route (#/invoices)


class PageErrors(BaseModel):
    errors: list[PageError] = Field(..., min_length=1, max_length=5)


@router.post("", status_code=202)
def client_errors(payload: PageErrors, db: Session = Depends(get_db),
                  user: SessionUser = Depends(get_current_user)) -> dict:
    from app.core.observability import current_request_id
    from app.core.shared_state import DbRateLimiter
    from app.services import user_problems
    if not DbRateLimiter("page_errors", max_requests=PER_TEN_MINUTES, window_seconds=600).is_allowed(
            db, str(user.user_id)):
        return {"kept": 0}
    kept = user_problems.record_page_errors(user, [e.model_dump() for e in payload.errors],
                                            request_id=current_request_id())
    return {"kept": kept}
