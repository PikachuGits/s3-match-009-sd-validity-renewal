"""供需条目 sd_item：有效期、到期关闭、stale 标记与续期计数。

时间口径（实现假设，README 中已声明）：
- ``updated_at`` 只反映业务内容更新（创建、续期、外部编辑），
  定时任务的维护性写入（提醒标记 / stale / 自动关闭）不推进 ``updated_at``，
  否则「90 天未更新」判定会被任务自身重置。
- ``expiry_reminded_at`` 每个有效期周期只提醒一次；续期成功后清空，
  新的有效期再次进入 7 天窗口时可再提醒（按周期去重，而非条目终身一次）。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import CommonColumns

ITEM_TYPES = ("supply", "demand")
PUBLISHER_TYPES = ("employee", "member")
ITEM_STATUSES = ("draft", "published", "closed")
CLOSE_REASONS = ("expired", "manual", "withdrawn")

MAX_RENEWALS = 3
RENEW_DAYS_CHOICES = (30, 60, 90)
REMIND_WINDOW_DAYS = 7
STALE_AFTER_DAYS = 90


class SdItem(CommonColumns, Base):
    __tablename__ = "sd_item"

    item_type: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)

    publisher_type: Mapped[str] = mapped_column(String(16), nullable=False)
    publisher_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    owner_employee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )

    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'draft'")
    )
    close_reason: Mapped[str | None] = mapped_column(String(16), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    stale: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    renew_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    expiry_reminded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "item_type IN ('supply', 'demand')", name="ck_sd_item_item_type"
        ),
        CheckConstraint(
            "publisher_type IN ('employee', 'member')", name="ck_sd_item_publisher_type"
        ),
        CheckConstraint(
            "status IN ('draft', 'published', 'closed')", name="ck_sd_item_status"
        ),
        CheckConstraint(
            "close_reason IS NULL OR close_reason IN ('expired', 'manual', 'withdrawn')",
            name="ck_sd_item_close_reason",
        ),
        CheckConstraint(
            "(status = 'closed' AND close_reason IS NOT NULL)"
            " OR (status <> 'closed' AND close_reason IS NULL)",
            name="ck_sd_item_closed_with_reason",
        ),
        CheckConstraint(
            "status <> 'published' OR valid_until IS NOT NULL",
            name="ck_sd_item_published_valid_until",
        ),
        CheckConstraint(
            "renew_count >= 0 AND renew_count <= 3", name="ck_sd_item_renew_count"
        ),
        Index(
            "ix_sd_item_published_valid_until",
            "valid_until",
            postgresql_where=text("status = 'published' AND deleted_at IS NULL"),
        ),
        Index(
            "ix_sd_item_published_updated_at",
            "updated_at",
            postgresql_where=text("status = 'published' AND deleted_at IS NULL"),
        ),
    )