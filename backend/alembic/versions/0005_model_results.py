"""Results from the AI team's model service: ranked risk reviews and camera checks.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-30

model_reviews: one row per call to the model service's /v1/review, with what it returned for every
hotspot (rain inputs, flood-risk ranking score, priority, reasons). Kept for 7 days.

camera_checks: one row per photo sent to /v1/frame. Only the numbers are kept (water fraction,
people counts, model versions): the photo and its overlay are never stored.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "model_reviews",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_through", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("flood_model_status", sa.String(64), nullable=True),
        sa.Column("flood_model_provenance", JSONB, nullable=True),
        sa.Column("thresholds_note", sa.Text, nullable=True),
        sa.Column("priorities", JSONB, nullable=False),
    )
    op.create_index("ix_model_reviews_received_at", "model_reviews", ["received_at"])
    op.create_table(
        "camera_checks",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("hotspot_id", sa.String(32), sa.ForeignKey("hotspots.hotspot_id", ondelete="SET NULL"),
                  nullable=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("road_percent", sa.Integer, nullable=False),
        sa.Column("model_version", sa.String(128), nullable=False),
        sa.Column("status", sa.String(64), nullable=False),
        sa.Column("region", sa.String(32), nullable=False),
        sa.Column("water_fraction", sa.Float, nullable=False),
        sa.Column("image_width", sa.Integer, nullable=True),
        sa.Column("image_height", sa.Integer, nullable=True),
        sa.Column("people_status", sa.String(32), nullable=False),
        sa.Column("people_model", sa.String(128), nullable=True),
        sa.Column("people_count", sa.Integer, nullable=True),
        sa.Column("people_count_low", sa.Integer, nullable=True),
        sa.Column("people_count_high", sa.Integer, nullable=True),
        sa.Column("people_in_road_area", sa.Integer, nullable=True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("origin", sa.String(64), nullable=False),
    )
    op.create_index("ix_camera_checks_hotspot_received", "camera_checks", ["hotspot_id", "received_at"])


def downgrade() -> None:
    op.drop_table("camera_checks")
    op.drop_table("model_reviews")
