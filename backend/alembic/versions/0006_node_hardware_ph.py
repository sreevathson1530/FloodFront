"""pH per reading, and the parts fitted to each node.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-30

sensor_readings.ph_pin_mv: the PH-4502C output as millivolts at the ESP32 pin, like turbidity_pin_mv.
The server applies the node's divider ratio and its two-buffer calibration (pH 4.0 and 7.0) when read.

nodes.hardware: which parts of the FloodFront node kit are fitted (part keys such as "jsn_sr04t"),
so the console can list them. Null for nodes registered before this.
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sensor_readings", sa.Column("ph_pin_mv", sa.Float(), nullable=True))
    op.add_column("nodes", sa.Column("hardware", sa.ARRAY(sa.String(32)), nullable=True))


def downgrade() -> None:
    op.drop_column("nodes", "hardware")
    op.drop_column("sensor_readings", "ph_pin_mv")
