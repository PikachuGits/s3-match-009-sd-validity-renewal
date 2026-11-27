"""续期流水 sd_item_renewal：每次成功续期留痕，便于审计与对账。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.common import CommonColumns


class SdItemRenewal(CommonColumns, Base):
    __tablename__ = "sd_item_renewal"

    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("sd_item.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    days: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_valid_until: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    new_valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    operator_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    operator_type: Mapped[str] = mapped_column(String(16), nullable=False)

    __table_args__ = (
        CheckConstraint("days IN (30, 60, 90)", name="ck_sd_item_renewal_days"),
        CheckConstraint(
            "operator_type IN ('employee', 'member')",
            name="ck_sd_item_renewal_operator_type",
        ),
        CheckConstraint(
            "new_valid_until > previous_valid_until",
            name="ck_sd_item_renewal_forward_only",
        ),
    )