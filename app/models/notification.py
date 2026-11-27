"""通知记录 notification：员工站内通知落库；会员订阅消息经接口桩送达并留痕。

按有效期周期去重：partial unique index (item_id, expiry_cycle)
保证同一条目同一 valid_until 周期至多一条到期提醒（数据库级兜底，
即使任务并发或重跑也不会重复提醒）。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import CommonColumns


class Notification(CommonColumns, Base):
    __tablename__ = "notification"

    recipient_type: Mapped[str] = mapped_column(String(16), nullable=False)
    recipient_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sd_item.id", ondelete="CASCADE"),
        nullable=False,
    )
    expiry_cycle: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "recipient_type IN ('employee', 'member')",
            name="ck_notification_recipient_type",
        ),
        CheckConstraint(
            "channel IN ('in_app', 'miniapp_subscription')",
            name="ck_notification_channel",
        ),
        CheckConstraint("kind IN ('expiry_reminder')", name="ck_notification_kind"),
        CheckConstraint(
            "(recipient_type = 'employee' AND channel = 'in_app')"
            " OR (recipient_type = 'member' AND channel = 'miniapp_subscription')",
            name="ck_notification_recipient_channel",
        ),
        CheckConstraint(
            "kind <> 'expiry_reminder' OR expiry_cycle IS NOT NULL",
            name="ck_notification_reminder_cycle",
        ),
        Index(
            "uq_notification_reminder_per_cycle",
            "item_id",
            "expiry_cycle",
            unique=True,
            postgresql_where=text("kind = 'expiry_reminder'"),
        ),
        Index("ix_notification_recipient", "recipient_type", "recipient_id"),
    )