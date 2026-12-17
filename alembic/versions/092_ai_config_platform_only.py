"""The AI settings are one platform row; the per-company copies go, with the plain-text keys in them (2026-12-17,
scenario DD1).

Before migration 035 the AI provider wiring (``app_settings`` key ``ai_config``) was saved per company, with the
provider's API key in plain text. Since 035 it is one row with ``company_id IS NULL`` and its keys are encrypted,
but the fallback to the old per-company rows sorted by a column ``app_settings`` doesn't have: the load failed, the
environment's settings applied, and those rows were never read again. They still held a Metis key in plain text —
in the database, the live copy and every backup.

The platform row and every other setting stay. Nothing to undo: a key isn't put back in plain text.

Revision ID: 092
Revises: 091
Create Date: 2026-12-17
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "092"
down_revision: Union[str, None] = "091"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM app_settings WHERE key = 'ai_config' AND company_id IS NOT NULL"))


def downgrade() -> None:
    pass
