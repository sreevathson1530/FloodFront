"""Keep the turbidity pin voltage on each derived reading, for the live sensor chart.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30

The value is stored exactly as the gateway sent it (millivolts at the ESP32 pin, §6.2). The
node's divider ratio is applied when the reading is read, so the whole history stays one
consistent series if the ratio is set or corrected later. Readings stored before this
migration have no value here (null): nothing is back-filled or guessed.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sensor_readings", sa.Column("turbidity_pin_mv", sa.Float, nullable=True))


def downgrade() -> None:
    op.drop_column("sensor_readings", "turbidity_pin_mv")
