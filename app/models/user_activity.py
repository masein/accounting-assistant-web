"""What each person did, one row per request and per page they opened (the owner, 2026-12-24, scenarios DE6–DE9).

``user_problems`` keeps what went wrong, and the audit log keeps logins and what was saved; a person who only
looked around left nothing else. Asked what a customer did on a day with eight logins, Nightshift could only say
"nothing saved". Now every request a signed-in person makes (the web, a phone, the bot, an API key) is kept with
its route template, status and time, plus the page of the web app it came from; each page the web app opens
is a ``view``. Nightshift's daily review and Shadow's customer reports read it from the live copy.

Not a TenantMixin table, as ``user_problems``: reads filter by company explicitly. Written in batches off the
request (app/services/user_activity.py), kept for ``KEEP_DAYS``.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class UserActivity(Base):
    __tablename__ = "user_activity"
    __table_args__ = (
        Index("ix_user_activity_user_created", "user_id", "created_at"),
        Index("ix_user_activity_company_created", "company_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # when the request came in, not when the batch was written
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    user_id: Mapped[str] = mapped_column(String(64))
    username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    kind: Mapped[str] = mapped_column(String(8), default="request")       # request | view (a page the web app opened)
    channel: Mapped[str] = mapped_column(String(8), default="web")        # web | phone | bot | api
    method: Mapped[str | None] = mapped_column(String(8), nullable=True)
    path: Mapped[str | None] = mapped_column(String(200), nullable=True)  # never the query
    route: Mapped[str | None] = mapped_column(String(200), nullable=True)  # its template: /invoices/{invoice_id}
    page: Mapped[str | None] = mapped_column(String(80), nullable=True)    # the web app's page: invoices
    status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # a request the page makes by itself (the bell's and support's polls), not something the person did
    background: Mapped[bool] = mapped_column(Boolean, default=False)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
