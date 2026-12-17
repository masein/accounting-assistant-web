"""What went wrong for each person, and why an AI call failed (the owner, 2026-12-18, DE1–DE5).

Metis rejected production's key for eleven days (DD) and the only trace was a question with no reply: an AI call
was kept as ``outcome = 'error'`` with no reason, and a failed request was a log line on the server. The owner
wants Nightshift to read every customer's day and see what got in their way.

* ``ai_usage_events.error``: why a provider call failed, in a line, with no key or URL query in it.
* ``user_problems``: one row per problem a person met — a request refused (4xx other than 401) or failed (5xx),
  a reply the assistant couldn't give, an error in the web page's own script — with who, where and the request
  id. Not a tenant table (as ``ai_usage_events``): reads filter by company explicitly.

Safe to run twice; a fresh database gets both from ``create_all``.

Revision ID: 093
Revises: 092
Create Date: 2026-12-18
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "093"
down_revision: Union[str, None] = "092"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "error" not in {c["name"] for c in insp.get_columns("ai_usage_events")}:
        op.add_column("ai_usage_events", sa.Column("error", sa.String(300), nullable=True))
    if not insp.has_table("user_problems"):
        op.create_table(
            "user_problems",
            sa.Column("id", UUID(as_uuid=True), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("company_id", UUID(as_uuid=True), nullable=True),
            sa.Column("user_id", sa.String(64), nullable=True),
            sa.Column("username", sa.String(128), nullable=True),
            sa.Column("kind", sa.String(16), nullable=False),
            sa.Column("channel", sa.String(16), nullable=False),
            sa.Column("method", sa.String(8), nullable=True),
            sa.Column("path", sa.String(200), nullable=True),
            sa.Column("route", sa.String(200), nullable=True),
            sa.Column("status", sa.Integer(), nullable=True),
            sa.Column("detail", sa.String(300), nullable=True),
            sa.Column("request_id", sa.String(64), nullable=True),
        )
        op.create_index("ix_user_problems_created_at", "user_problems", ["created_at"])
        op.create_index("ix_user_problems_company_created", "user_problems", ["company_id", "created_at"])
        op.create_index("ix_user_problems_user_created", "user_problems", ["user_id", "created_at"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if insp.has_table("user_problems"):
        op.drop_table("user_problems")
    if "error" in {c["name"] for c in insp.get_columns("ai_usage_events")}:
        op.drop_column("ai_usage_events", "error")
