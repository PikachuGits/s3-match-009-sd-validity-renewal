"""定时任务基础设施表：数据库租约（单实例保证）与运行流水。

属基础设施表而非业务表，不带 org_id / site_id 等统一业务列。
租约获取为单条原子 UPSERT：仅当现有租约已过期才允许抢占，
并发下只有一个实例能拿到 RETURNING 行。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class JobLease(Base):
    __tablename__ = "job_lease"

    job_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    holder_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class JobRun(Base):
    __tablename__ = "job_run"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    job_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    holder_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reminded_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    closed_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    stale_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))