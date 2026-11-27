"""续期接口的请求 / 响应模型。

真实平台的身份来自网关鉴权（对接点，README 已声明）；
本单独立交付，操作者身份由请求体显式携带，服务层按
「发布人或负责员工」校验权限。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class RenewRequest(BaseModel):
    days: Literal[30, 60, 90]
    operator_id: uuid.UUID
    operator_type: Literal["employee", "member"]


class RenewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    valid_until: datetime
    renew_count: int
    stale: bool
    updated_at: datetime


class ErrorResponse(BaseModel):
    code: str
    message: str