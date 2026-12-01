"""Live messages kept for polling screens (LIVE_TRANSPORT=poll, serverless hosting).

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-30

On a serverless host there is no long-running process to push WebSocket messages, so each message
the backend would have pushed is written here, and screens ask for the ones after the last id they
saw. Rows are short-lived (pruned after a few minutes). This is not the audit log: alert_events and
audit_log stay the record of what happened.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "live_events",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("type", sa.String(32), nullable=False),
        sa.Column("message", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("live_events")
