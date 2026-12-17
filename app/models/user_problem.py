"""What went wrong for a person, one row per problem (the owner, 2026-12-18, scenarios DE1–DE5).

Metis rejected production's key for eleven days (DD) and nothing outside the chat said so: the failed turns left
no trace but a question with no reply. Now every request that fails for a signed-in person (a 4xx other than
401, any 5xx), every page error the web app reports and every reply the assistant couldn't give is kept here,
with who, where and why. Nightshift's daily review reads it from the live copy, next to the chats and the audit
log, to see each person's day and what got in their way.

Not a TenantMixin table, as ``ai_usage_events``: a failure can come before a company is known, and the
Default-company fold must never re-home it. Reads filter by company explicitly. Rows older than
``KEEP_DAYS`` (app/services/user_problems.py) are pruned as new ones are written.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UserProblem(Base):
    __tablename__ = "user_problems"
    __table_args__ = (
        Index("ix_user_problems_company_created", "company_id", "created_at"),
        Index("ix_user_problems_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    # server_error (5xx) | ai_unavailable (the assistant couldn't answer) | refused (a 4xx) | page_error (the web
    # page's own script failed)
    kind: Mapped[str] = mapped_column(String(16))
    channel: Mapped[str] = mapped_column(String(16), default="web")      # web | phone | bot
    method: Mapped[str | None] = mapped_column(String(8), nullable=True)  # GET, POST … or JS for a page error
    path: Mapped[str | None] = mapped_column(String(200), nullable=True)  # as requested, without the query
    route: Mapped[str | None] = mapped_column(String(200), nullable=True)  # its template: /invoices/{invoice_id}
    status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # why, when it is known: the error code the API sent (X-Error-Code / X-Error-Reason), the page's error message
    detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
