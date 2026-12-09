from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

STATUS_PENDING = "pending"
STATUS_UP = "up"
STATUS_DOWN = "down"


class Monitor(Base):
    """A website being watched, plus the result of its latest check."""

    __tablename__ = "monitors"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'up', 'down')", name="ck_monitors_status"),
        CheckConstraint("interval_seconds > 0", name="ck_monitors_interval_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(2048), unique=True)
    interval_seconds: Mapped[int] = mapped_column(Integer, server_default="60")
    paused: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))

    status: Mapped[str] = mapped_column(String(16), server_default=STATUS_PENDING)
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    # Time of the first failed check in the current failure streak. Becomes
    # the outage start once the streak reaches the failure threshold.
    first_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_check_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    last_response_time_ms: Mapped[int | None] = mapped_column(Integer)
    last_status_code: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    checks: Mapped[list["Check"]] = relationship(
        back_populates="monitor", cascade="all, delete-orphan", passive_deletes=True
    )
    outages: Mapped[list["Outage"]] = relationship(
        back_populates="monitor", cascade="all, delete-orphan", passive_deletes=True
    )


class Check(Base):
    """One HTTP check of a monitor."""

    __tablename__ = "checks"
    __table_args__ = (
        Index("ix_checks_monitor_checked_at", "monitor_id", text("checked_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    monitor_id: Mapped[int] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_up: Mapped[bool] = mapped_column(Boolean)
    status_code: Mapped[int | None] = mapped_column(Integer)
    response_time_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)

    monitor: Mapped[Monitor] = relationship(back_populates="checks")


class Outage(Base):
    """A continuous period during which a monitor was down."""

    __tablename__ = "outages"
    __table_args__ = (
        # A monitor can have at most one open (not yet ended) outage.
        Index(
            "uq_outages_one_open_per_monitor",
            "monitor_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_outages_monitor_started_at", "monitor_id", text("started_at DESC")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    monitor_id: Mapped[int] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    cause: Mapped[str | None] = mapped_column(Text)

    # Set once the matching Slack message has been delivered (or logged,
    # when no webhook is configured). Null means "still owed".
    down_alert_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recovery_alert_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    monitor: Mapped[Monitor] = relationship(back_populates="outages")
