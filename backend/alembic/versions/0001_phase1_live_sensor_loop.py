"""Phase 1: users, sessions, gateways, hotspots (empty), nodes, packets, readings, rules, alerts, audit.

Revision ID: 0001
Revises:
Create Date: 2026-11-29

Inserts only configuration, never data: the alert rule definitions (every numeric threshold
null and off, BUILD_PROMPT §9.1) and the global mode setting.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
NOW = sa.text("now()")
ROLES = "('wall','operator','approver','admin')"
SEVERITIES = "('low','moderate','high','critical')"


def _ts(name: str, nullable: bool = True, default: bool = False) -> sa.Column:
    return sa.Column(name, TS, nullable=nullable, server_default=NOW if default else None)


def upgrade() -> None:
    # PostGIS is required by the stack (§4); geometry columns arrive with hotspot import in Phase 2.
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "users",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("username", sa.String(64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(128), nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        _ts("created_at", False, True),
        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id")),
        sa.CheckConstraint(f"role IN {ROLES}", name="ck_users_role"),
        sa.CheckConstraint("username ~ '^[a-z0-9._-]{3,64}$'", name="ck_users_username"),
    )

    op.create_table(
        "sessions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        _ts("created_at", False, True),
        _ts("expires_at", False),
        _ts("last_seen_at", False, True),
        sa.Column("user_agent", sa.Text),
    )

    op.create_table(
        "gateways",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("gateway_id", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("key_prefix", sa.String(12), nullable=False),
        _ts("created_at", False, True),
        _ts("revoked_at"),
        _ts("last_seen_at"),
        _ts("last_heartbeat_at"),
        sa.Column("heartbeat_sender", sa.String(16)),
        sa.Column("heartbeat_serial_state", sa.String(16)),
        sa.Column("heartbeat_detail", sa.Text),
        sa.CheckConstraint("gateway_id ~ '^[A-Za-z0-9_-]{1,32}$'", name="ck_gateways_id"),
    )

    op.create_table(
        "hotspots",
        sa.Column("hotspot_id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("type", sa.String(48)),
        sa.Column("lat", sa.Float, nullable=False),
        sa.Column("lon", sa.Float, nullable=False),
        sa.Column("police_station", sa.String(160)),
        sa.Column("zone", sa.String(160)),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("vulnerability", sa.Float),
        _ts("imported_at", False, True),
        sa.Column("imported_by", sa.Integer, sa.ForeignKey("users.id")),
        sa.CheckConstraint("length(btrim(source)) > 0", name="ck_hotspots_source"),
        sa.CheckConstraint("lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180", name="ck_hotspots_latlon"),
        sa.CheckConstraint("vulnerability IS NULL OR vulnerability >= 0", name="ck_hotspots_vulnerability"),
    )

    op.create_table(
        "nodes",
        sa.Column("node_id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("lat", sa.Float),
        sa.Column("lon", sa.Float),
        sa.Column("hotspot_id", sa.String(32), sa.ForeignKey("hotspots.hotspot_id")),
        sa.Column("mount_height_cm", sa.Float),
        sa.Column("sensor_offset_cm", sa.Float),
        sa.Column("ultrasonic_model", sa.String(64)),
        sa.Column("min_range_cm", sa.Float),
        sa.Column("max_range_cm", sa.Float),
        sa.Column("out_of_range_tolerance_cm", sa.Float),
        sa.Column("expected_interval_s", sa.Integer, nullable=False),
        sa.Column("spike_limit_cm", sa.Float),
        sa.Column("rise_window_s", sa.Integer),
        sa.Column("rain_mm_per_tip", sa.Float),
        sa.Column("float_height_cm", sa.Float),
        sa.Column("ph_divider_ratio", sa.Float),
        sa.Column("turbidity_divider_ratio", sa.Float),
        sa.Column("ph_calibration", pg.JSONB),
        sa.Column("turbidity_calibration", pg.JSONB),
        sa.Column("low_battery_mv", sa.Integer),
        _ts("installed_at"),
        sa.Column("notes", sa.Text),
        sa.Column("status", sa.String(16), nullable=False, server_default="never_seen"),
        _ts("status_changed_at"),
        _ts("last_seen_at"),
        sa.Column("low_battery", sa.Boolean, nullable=False, server_default=sa.false()),
        _ts("created_at", False, True),
        _ts("updated_at", False, True),
        sa.CheckConstraint("node_id ~ '^[A-Za-z0-9_-]{1,32}$'", name="ck_nodes_id"),
        sa.CheckConstraint("status IN ('never_seen','online','stale','offline')", name="ck_nodes_status"),
        sa.CheckConstraint("expected_interval_s > 0", name="ck_nodes_interval"),
        sa.CheckConstraint("mount_height_cm IS NULL OR mount_height_cm > 0", name="ck_nodes_mount"),
        sa.CheckConstraint("rise_window_s IS NULL OR rise_window_s > 0", name="ck_nodes_rise_window"),
        sa.CheckConstraint("spike_limit_cm IS NULL OR spike_limit_cm > 0", name="ck_nodes_spike"),
        sa.CheckConstraint("rain_mm_per_tip IS NULL OR rain_mm_per_tip > 0", name="ck_nodes_rain"),
        sa.CheckConstraint(
            "(lat IS NULL AND lon IS NULL) OR (lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180)",
            name="ck_nodes_latlon",
        ),
    )

    op.create_table(
        "sensor_packets_raw",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("origin", sa.String(64), nullable=False, server_default="live"),
        sa.Column("node_id", sa.String(32), sa.ForeignKey("nodes.node_id"), nullable=False),
        sa.Column("boot_count", sa.BigInteger, nullable=False),
        sa.Column("seq", sa.BigInteger, nullable=False),
        sa.Column("gateway_id", sa.String(32)),
        sa.Column("fw", sa.String(32)),
        sa.Column("payload", pg.JSONB, nullable=False),
        _ts("gateway_received_at"),
        _ts("bridge_received_at"),
        _ts("server_received_at", False),
        _ts("observed_at", False),
        sa.UniqueConstraint("origin", "node_id", "boot_count", "seq", name="uq_packet_key"),
    )
    op.create_index("ix_packets_node_received", "sensor_packets_raw", ["node_id", "server_received_at"])
    op.create_index("ix_packets_received", "sensor_packets_raw", ["server_received_at"])

    op.create_table(
        "sensor_readings",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("raw_id", sa.BigInteger, sa.ForeignKey("sensor_packets_raw.id", ondelete="SET NULL")),
        sa.Column("origin", sa.String(64), nullable=False),
        sa.Column("node_id", sa.String(32), sa.ForeignKey("nodes.node_id"), nullable=False),
        sa.Column("boot_count", sa.BigInteger, nullable=False),
        sa.Column("seq", sa.BigInteger, nullable=False),
        _ts("observed_at", False),
        _ts("server_received_at", False),
        sa.Column("distance_cm", sa.Float),
        sa.Column("depth_cm", sa.Float),
        sa.Column("depth_reason", sa.String(32)),
        sa.Column("rise_cm_per_min", sa.Float),
        sa.Column("rise_reason", sa.String(32)),
        sa.Column("projected_min_to_unsafe", sa.Float),
        sa.Column("projected_reason", sa.String(32)),
        sa.Column("unsafe_depth_cm", sa.Float),
        sa.Column("temp_c", sa.Float),
        sa.Column("rain_tips_total", sa.BigInteger),
        sa.Column("rain_tips_delta", sa.BigInteger),
        sa.Column("rain_mm_15", sa.Float),
        sa.Column("rain_mm_60", sa.Float),
        sa.Column("rain_reason", sa.String(32)),
        sa.Column("float_wet", sa.Boolean),
        sa.Column("battery_mv", sa.Integer),
        sa.Column("rssi_dbm", sa.Float),
        sa.Column("snr_db", sa.Float),
        sa.Column("flags", pg.ARRAY(sa.String(32)), nullable=False, server_default="{}"),
        sa.Column("plotted", sa.Boolean, nullable=False),
        sa.CheckConstraint("depth_cm IS NOT NULL OR depth_reason IS NOT NULL", name="ck_readings_depth_reason"),
    )
    op.create_index("ix_readings_node_origin_time", "sensor_readings", ["node_id", "origin", "observed_at"])
    op.create_index("ix_readings_received", "sensor_readings", ["server_received_at"])

    op.create_table(
        "alert_rules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("rule_type", sa.String(48), nullable=False),
        sa.Column("rule_key", sa.String(48), nullable=False, server_default=""),
        sa.Column("label", sa.String(160), nullable=False),
        sa.Column("unit", sa.String(16)),
        sa.Column("threshold", sa.Float),
        sa.Column("severity", sa.String(16)),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("preset_source", sa.Text),
        sa.Column("suppression_min", sa.Integer, nullable=False, server_default="15"),
        sa.Column("sort", sa.Integer, nullable=False, server_default="0"),
        sa.Column("updated_by", sa.Integer, sa.ForeignKey("users.id")),
        _ts("updated_at", False, True),
        sa.UniqueConstraint("rule_type", "rule_key", name="uq_rule_type_key"),
        sa.CheckConstraint(f"severity IS NULL OR severity IN {SEVERITIES}", name="ck_rules_severity"),
        sa.CheckConstraint("suppression_min > 0", name="ck_rules_suppression"),
        # Q22: a numeric rule (it has a unit) can't be on without a threshold and a severity.
        sa.CheckConstraint(
            "NOT enabled OR unit IS NULL OR (threshold IS NOT NULL AND severity IS NOT NULL)",
            name="ck_rules_enabled_needs_values",
        ),
    )

    op.create_table(
        "alerts",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("rule_id", sa.Integer, sa.ForeignKey("alert_rules.id"), nullable=False),
        sa.Column("rule_type", sa.String(48), nullable=False),
        sa.Column("rule_key", sa.String(48), nullable=False),
        sa.Column("family", sa.String(48), nullable=False),
        sa.Column("subject_key", sa.String(128), nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("severity", sa.String(16)),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("origin", sa.String(64), nullable=False),
        sa.Column("node_id", sa.String(32), sa.ForeignKey("nodes.node_id")),
        sa.Column("hotspot_id", sa.String(32), sa.ForeignKey("hotspots.hotspot_id")),
        sa.Column("camera_id", sa.String(32)),
        sa.Column("evidence", pg.JSONB, nullable=False, server_default="{}"),
        sa.Column("preset_source", sa.Text),
        _ts("crossed_at", False),
        _ts("opened_at", False, True),
        _ts("last_notified_at", False, True),
        _ts("last_triggered_at", False, True),
        sa.Column("trigger_count", sa.Integer, nullable=False, server_default="1"),
        _ts("cleared_at"),
        _ts("escalated_at"),
        sa.Column("supersedes_id", sa.BigInteger, sa.ForeignKey("alerts.id")),
        _ts("acknowledged_at"),
        sa.Column("acknowledged_by", sa.Integer, sa.ForeignKey("users.id")),
        _ts("approved_at"),
        sa.Column("approved_by", sa.Integer, sa.ForeignKey("users.id")),
        _ts("issued_at"),
        sa.Column("issued_by", sa.Integer, sa.ForeignKey("users.id")),
        _ts("closed_at"),
        sa.Column("closed_by", sa.Integer, sa.ForeignKey("users.id")),
        sa.Column("dismissed_reason", sa.Text),
        sa.CheckConstraint(f"severity IS NULL OR severity IN {SEVERITIES}", name="ck_alerts_severity"),
        sa.CheckConstraint(
            "status IN ('open','acknowledged','approved','issued','resolved','dismissed')", name="ck_alerts_status"
        ),
        sa.CheckConstraint(
            "status <> 'dismissed' OR length(btrim(coalesce(dismissed_reason, ''))) > 0", name="ck_alerts_dismiss_reason"
        ),
    )
    op.create_index("ix_alerts_family_subject", "alerts", ["family", "subject_key", "origin", "opened_at"])
    op.create_index("ix_alerts_status", "alerts", ["status"])

    op.create_table(
        "alert_events",
        sa.Column("id", sa.BigInteger, primary_key=True),
        _ts("at", False, True),
        sa.Column("actor_user_id", sa.Integer, sa.ForeignKey("users.id")),
        sa.Column("actor_label", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(24), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("alert_id", sa.BigInteger, sa.ForeignKey("alerts.id")),
        sa.Column("action", sa.String(48), nullable=False),
        sa.Column("before", pg.JSONB),
        sa.Column("after", pg.JSONB),
        sa.Column("note", sa.Text),
    )
    op.create_index("ix_alert_events_at", "alert_events", ["at"])
    op.create_index("ix_alert_events_entity", "alert_events", ["entity_type", "entity_id"])
    op.create_index("ix_alert_events_alert", "alert_events", ["alert_id"])
    op.execute(
        """
        CREATE FUNCTION alert_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'alert_events is append-only: % is not allowed', TG_OP;
        END
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER alert_events_no_change BEFORE UPDATE OR DELETE ON alert_events "
        "FOR EACH ROW EXECUTE FUNCTION alert_events_append_only()"
    )
    op.execute(
        "CREATE TRIGGER alert_events_no_truncate BEFORE TRUNCATE ON alert_events "
        "FOR EACH STATEMENT EXECUTE FUNCTION alert_events_append_only()"
    )

    op.create_table(
        "integration_status",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("label", sa.String(128), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default="never_connected"),
        _ts("last_message_at"),
        sa.Column("messages", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("duplicates", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("rejected", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("last_errors", pg.JSONB, nullable=False, server_default="[]"),
        sa.Column("unknown_node_ids", pg.JSONB, nullable=False, server_default="[]"),
        _ts("updated_at", False, True),
    )

    op.create_table(
        "settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", pg.JSONB, nullable=False),
        sa.Column("updated_by", sa.Integer, sa.ForeignKey("users.id")),
        _ts("updated_at", False, True),
    )

    # Configuration only. Every numeric threshold starts null and off (§9.1).
    rules = sa.table(
        "alert_rules",
        sa.column("rule_type", sa.String),
        sa.column("rule_key", sa.String),
        sa.column("label", sa.String),
        sa.column("unit", sa.String),
        sa.column("threshold", sa.Float),
        sa.column("severity", sa.String),
        sa.column("enabled", sa.Boolean),
        sa.column("sort", sa.Integer),
    )
    op.bulk_insert(
        rules,
        [
            dict(rule_type="depth_above_cm", rule_key="people_unsafe", label="Water depth unsafe for people",
                 unit="cm", threshold=None, severity=None, enabled=False, sort=10),
            dict(rule_type="depth_above_cm", rule_key="small_car_unsafe", label="Water depth unsafe for small cars",
                 unit="cm", threshold=None, severity=None, enabled=False, sort=20),
            dict(rule_type="depth_above_cm", rule_key="large_vehicle_unsafe",
                 label="Water depth unsafe for larger vehicles",
                 unit="cm", threshold=None, severity=None, enabled=False, sort=30),
            # §9.1 gives this rule a 15 min default. It stays off, and it also needs the people-unsafe depth.
            dict(rule_type="projected_time_to_unsafe_below_min", rule_key="",
                 label="Projected time to the people-unsafe depth",
                 unit="min", threshold=15, severity=None, enabled=False, sort=40),
            # On by default (§9.1). Severity Critical comes from §6.4.
            dict(rule_type="sensor_ceiling_reached", rule_key="", label="Water at the sensor ceiling",
                 unit=None, threshold=None, severity="critical", enabled=True, sort=50),
            # On by default (§9.1). The prompt sets no severity, so it stays "not set" until an admin picks one.
            dict(rule_type="node_offline", rule_key="", label="Sensor node offline",
                 unit=None, threshold=None, severity=None, enabled=True, sort=60),
            dict(rule_type="sensors_disagree", rule_key="", label="Float switch and ultrasonic disagree",
                 unit=None, threshold=None, severity=None, enabled=False, sort=70),
            dict(rule_type="low_battery", rule_key="", label="Node battery low (threshold set per node)",
                 unit=None, threshold=None, severity=None, enabled=False, sort=80),
        ],
    )
    op.execute("INSERT INTO settings (key, value) VALUES ('mode', '{\"mode\": \"live\"}'::jsonb)")


def downgrade() -> None:
    for table in (
        "settings", "integration_status", "alert_events", "alerts", "alert_rules",
        "sensor_readings", "sensor_packets_raw", "nodes", "hotspots", "gateways", "sessions", "users",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION IF EXISTS alert_events_append_only()")
