"""What each person did: every request and every page they opened (the owner, 2026-12-24, DE6–DE9).

``user_activity``: one row per request a signed-in person made (route template, status, time, the web page it
came from) and per page the web app opened. Asked what a customer did on a day with eight logins, Nightshift
could only say "nothing saved": the audit log keeps logins and saves, not what someone looked at. Not a tenant
table (as ``user_problems``): reads filter by company explicitly.

Safe to run twice; a fresh database gets it from ``create_all``.

Revision ID: 094
Revises: 093
Create Date: 2026-12-24
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "094"
down_revision: Union[str, None] = "093"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("user_activity"):
        return
    op.create_table(
        "user_activity",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("company_id", UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("username", sa.String(128), nullable=True),
        sa.Column("kind", sa.String(8), nullable=False, server_default="request"),
        sa.Column("channel", sa.String(8), nullable=False, server_default="web"),
        sa.Column("method", sa.String(8), nullable=True),
        sa.Column("path", sa.String(200), nullable=True),
        sa.Column("route", sa.String(200), nullable=True),
        sa.Column("page", sa.String(80), nullable=True),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("ms", sa.Integer(), nullable=True),
        sa.Column("background", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("request_id", sa.String(64), nullable=True),
    )
    op.create_index("ix_user_activity_created_at", "user_activity", ["created_at"])
    op.create_index("ix_user_activity_user_created", "user_activity", ["user_id", "created_at"])
    op.create_index("ix_user_activity_company_created", "user_activity", ["company_id", "created_at"])


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table("user_activity"):
        op.drop_table("user_activity")
