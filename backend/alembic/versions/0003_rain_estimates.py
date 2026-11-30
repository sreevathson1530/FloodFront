"""Rain estimates per hotspot from an outside weather source (Open-Meteo).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-30

One row per hotspot, replaced on every refresh: the latest model estimate and the series it was
summed from. These are model estimates for the grid cell around the hotspot, not gauge readings,
so they live apart from sensor_readings and carry their own source and times.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rain_estimates",
        sa.Column("hotspot_id", sa.String(32), sa.ForeignKey("hotspots.hotspot_id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("grid_lat", sa.Float, nullable=True),
        sa.Column("grid_lon", sa.Float, nullable=True),
        sa.Column("model_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mm_15", sa.Float, nullable=True),
        sa.Column("mm_60", sa.Float, nullable=True),
        sa.Column("mm_24h", sa.Float, nullable=True),
        sa.Column("mm_7d", sa.Float, nullable=True),
        sa.Column("series_7d", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
    )


def downgrade() -> None:
    op.drop_table("rain_estimates")
