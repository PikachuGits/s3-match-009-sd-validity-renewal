"""测试数据工厂：全部为虚构 UUID / 文案，不含任何真实个人或企业信息。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.models.sd_item import SdItem

ORG_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
SITE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b2")

T0 = datetime(2026, 11, 27, 2, 0, 0, tzinfo=UTC)

_UNSET = object()


def make_item(
    session: Session,
    *,
    now: datetime = T0,
    valid_until: datetime | None = _UNSET,  # type: ignore[assignment]
    publisher_type: str = "employee",
    publisher_id: uuid.UUID | None = None,
    owner_employee_id: uuid.UUID | None = None,
    status: str = "published",
    close_reason: str | None = None,
    updated_at: datetime | None = None,
    stale: bool = False,
    renew_count: int = 0,
    expiry_reminded_at: datetime | None = None,
    deleted_at: datetime | None = None,
    item_type: str = "supply",
    title: str = "虚构测试条目",
) -> SdItem:
    item = SdItem(
        org_id=ORG_ID,
        site_id=SITE_ID,
        created_at=now,
        created_by=publisher_id,
        updated_at=updated_at if updated_at is not None else now,
        deleted_at=deleted_at,
        item_type=item_type,
        title=title,
        publisher_type=publisher_type,
        publisher_id=publisher_id if publisher_id is not None else uuid.uuid4(),
        owner_employee_id=owner_employee_id,
        status=status,
        close_reason=close_reason,
        valid_until=(
            (now + timedelta(days=30) if status == "published" else None)
            if valid_until is _UNSET
            else valid_until
        ),
        stale=stale,
        renew_count=renew_count,
        expiry_reminded_at=expiry_reminded_at,
    )
    session.add(item)
    session.flush()
    return item