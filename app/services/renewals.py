"""续期服务：POST /api/sd/items/{id}/renew 的领域逻辑。

规则（工单原文）：
- days 只能取 30 / 60 / 90；
- 发布人或负责员工可操作；
- 同一条目最多续期 3 次，第 4 次返回 422；
- 续期后 valid_until 自当前有效期末尾顺延 days 天，并清除 stale。

实现假设（README 已声明，需买方确认）：
- 仅 published 且未软删除的条目可续期；draft / closed 返回 422；
- 续期视为一次业务更新：推进 updated_at、清空 expiry_reminded_at，
  新周期再次进入 7 天窗口时可重新提醒（按周期去重）。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.sd_item import MAX_RENEWALS, RENEW_DAYS_CHOICES, SdItem
from app.models.sd_item_renewal import SdItemRenewal
from app.services.errors import ServiceError


def renew_item(
    session: Session,
    item_id: uuid.UUID,
    *,
    days: int,
    operator_id: uuid.UUID,
    operator_type: str,
    now: datetime,
) -> SdItem:
    """成功返回更新后的条目（调用方负责 commit）；失败抛 ServiceError。"""

    item = session.execute(
        select(SdItem)
        .where(SdItem.id == item_id, SdItem.deleted_at.is_(None))
        .with_for_update()
    ).scalar_one_or_none()
    if item is None:
        raise ServiceError(404, "item_not_found", "供需条目不存在或已删除")

    if days not in RENEW_DAYS_CHOICES:
        raise ServiceError(422, "invalid_days", "days 只能取 30 / 60 / 90")

    is_publisher = item.publisher_id == operator_id and item.publisher_type == operator_type
    is_owner_employee = (
        operator_type == "employee"
        and item.owner_employee_id is not None
        and item.owner_employee_id == operator_id
    )
    if not (is_publisher or is_owner_employee):
        raise ServiceError(403, "forbidden", "只有发布人或负责员工可以续期")

    if item.status != "published":
        raise ServiceError(422, "not_published", "只有在架（published）条目可以续期")

    if item.renew_count >= MAX_RENEWALS:
        raise ServiceError(422, "renew_limit_reached", "最多续期 3 次，本条目已达上限")

    assert item.valid_until is not None  # published 条目由 CHECK 保证
    previous = item.valid_until
    new_valid_until = previous + timedelta(days=days)

    item.valid_until = new_valid_until
    item.renew_count += 1
    item.stale = False
    item.expiry_reminded_at = None
    item.updated_at = now

    session.add(
        SdItemRenewal(
            item_id=item.id,
            org_id=item.org_id,
            site_id=item.site_id,
            created_at=now,
            created_by=operator_id,
            updated_at=now,
            days=days,
            previous_valid_until=previous,
            new_valid_until=new_valid_until,
            operator_id=operator_id,
            operator_type=operator_type,
        )
    )
    session.flush()
    return item