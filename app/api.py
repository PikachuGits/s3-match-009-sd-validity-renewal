"""FastAPI 应用：POST /api/sd/items/{id}/renew。

引擎 / 会话工厂 / 时钟 / 通知客户端均可依赖注入覆盖，
测试用冻结时钟 + 测试库驱动，不改一行业务代码。
"""

# 注意：本模块不使用 `from __future__ import annotations`——
# 路由定义在 create_app 闭包内，Annotated[..., Depends(局部函数)] 需要真实对象求值。

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.clock import Clock, SystemClock
from app.db import make_engine, make_session_factory
from app.schemas import RenewRequest, RenewResponse
from app.services.errors import ServiceError
from app.services.renewals import renew_item


def create_app(
    engine: Engine | None = None,
    clock: Clock | None = None,
) -> FastAPI:
    app = FastAPI(title="S3-MATCH-009 供需有效期与续期")

    engine = engine if engine is not None else make_engine()
    factory = make_session_factory(engine)
    app.state.engine = engine
    app.state.session_factory = factory
    app.state.clock = clock if clock is not None else SystemClock()

    def get_session() -> Iterator[Session]:
        session = app.state.session_factory()
        try:
            yield session
        finally:
            session.close()

    def get_clock() -> Clock:
        return app.state.clock

    @app.exception_handler(ServiceError)
    async def service_error_handler(request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message},
        )

    @app.post(
        "/api/sd/items/{item_id}/renew",
        response_model=RenewResponse,
        responses={
            403: {"description": "非发布人且非负责员工"},
            404: {"description": "条目不存在或已删除"},
            422: {"description": "days 非法 / 非在架条目 / 超过 3 次续期上限"},
        },
    )
    def renew(
        item_id: uuid.UUID,
        body: RenewRequest,
        session: Annotated[Session, Depends(get_session)],
        clock: Annotated[Clock, Depends(get_clock)],
    ) -> RenewResponse:
        item = renew_item(
            session,
            item_id,
            days=body.days,
            operator_id=body.operator_id,
            operator_type=body.operator_type,
            now=clock.now(),
        )
        session.commit()
        return RenewResponse.model_validate(item)

    return app