"""Initial schema: monitors, checks, outages

Revision ID: 0001
Revises:
Create Date: 2026-12-09
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "monitors",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("url", sa.String(2048), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("first_failure_at", sa.DateTime(timezone=True)),
        sa.Column("last_checked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "next_check_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_response_time_ms", sa.Integer()),
        sa.Column("last_status_code", sa.Integer()),
        sa.Column("last_error", sa.Text()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("url", name="uq_monitors_url"),
        sa.CheckConstraint("status IN ('pending', 'up', 'down')", name="ck_monitors_status"),
        sa.CheckConstraint("interval_seconds > 0", name="ck_monitors_interval_positive"),
    )
    op.create_index("ix_monitors_next_check_at", "monitors", ["next_check_at"])

    op.create_table(
        "checks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "monitor_id",
            sa.Integer(),
            sa.ForeignKey("monitors.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_up", sa.Boolean(), nullable=False),
        sa.Column("status_code", sa.Integer()),
        sa.Column("response_time_ms", sa.Integer()),
        sa.Column("error", sa.Text()),
    )
    op.create_index(
        "ix_checks_monitor_checked_at",
        "checks",
        ["monitor_id", sa.text("checked_at DESC")],
    )

    op.create_table(
        "outages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "monitor_id",
            sa.Integer(),
            sa.ForeignKey("monitors.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.Column("duration_seconds", sa.Integer()),
        sa.Column("cause", sa.Text()),
        sa.Column("down_alert_sent_at", sa.DateTime(timezone=True)),
        sa.Column("recovery_alert_sent_at", sa.DateTime(timezone=True)),
    )
    op.create_index(
        "uq_outages_one_open_per_monitor",
        "outages",
        ["monitor_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_index(
        "ix_outages_monitor_started_at",
        "outages",
        ["monitor_id", sa.text("started_at DESC")],
    )


def downgrade() -> None:
    op.drop_table("outages")
    op.drop_table("checks")
    op.drop_table("monitors")
