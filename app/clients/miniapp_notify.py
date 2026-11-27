"""会员端小程序订阅消息通知接口桩。

对接点（README 已声明）：真实环境由「通知中心」工单提供
POST /api/notify/miniapp-subscription（member_id、template_key、payload），
本单以 StubMiniappNotifier 先行：不外发任何请求，返回稳定的桩回执 id，
调用方将回执落库到 notification.external_id / sent_at。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol


@dataclass(frozen=True)
class NotifyReceipt:
    external_id: str
    accepted_at: datetime


class MiniappNotifier(Protocol):
    def send_subscription(
        self,
        *,
        member_id: uuid.UUID,
        template_key: str,
        payload: dict[str, Any],
        now: datetime,
    ) -> NotifyReceipt: ...


@dataclass
class StubMiniappNotifier:
    """记录每次调用，供测试断言；生产中替换为真实通知中心客户端。"""

    calls: list[dict[str, Any]] = field(default_factory=list)

    def send_subscription(
        self,
        *,
        member_id: uuid.UUID,
        template_key: str,
        payload: dict[str, Any],
        now: datetime,
    ) -> NotifyReceipt:
        self.calls.append(
            {
                "member_id": member_id,
                "template_key": template_key,
                "payload": payload,
                "now": now,
            }
        )
        return NotifyReceipt(external_id=f"stub-{uuid.uuid4().hex[:12]}", accepted_at=now)


EXPIRY_TEMPLATE_KEY = "sd_item_expiry_reminder"