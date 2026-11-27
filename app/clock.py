"""可注入时钟：业务时间一律显式传入，测试用冻结时间驱动。

数据库 server_default now() 只兜底基础设施字段；所有有效期判定、
提醒 / 关闭 / stale / 续期写入均使用本模块提供的 ``now``，
保证冻结时间测试与真实运行行为完全一致。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class FrozenClock:
    """测试用：时间冻结在给定时刻，可手动拨动。"""

    def __init__(self, fixed: datetime) -> None:
        if fixed.tzinfo is None:
            raise ValueError("FrozenClock requires a timezone-aware datetime")
        self._fixed = fixed

    def now(self) -> datetime:
        return self._fixed

    def set(self, fixed: datetime) -> None:
        if fixed.tzinfo is None:
            raise ValueError("FrozenClock requires a timezone-aware datetime")
        self._fixed = fixed