"""续期接口测试（验收标准 3 / 4 + 权限与边界），冻结时钟驱动。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from helpers import T0, make_item
from sqlalchemy import select

from app.api import create_app
from app.clock import FrozenClock
from app.models.sd_item import SdItem
from app.models.sd_item_renewal import SdItemRenewal
from app.tasks.validity_job import run_validity_job


@pytest.fixture()
def clock():
    return FrozenClock(T0)


@pytest.fixture()
def client(engine, clock):
    app = create_app(engine=engine, clock=clock)
    with TestClient(app) as c:
        yield c


def _post(client, item_id, days=30, operator_id=None, operator_type="employee"):
    return client.post(
        f"/api/sd/items/{item_id}/renew",
        json={
            "days": days,
            "operator_id": str(operator_id or uuid.uuid4()),
            "operator_type": operator_type,
        },
    )


# ---------- 验收标准 4：valid_until 正确顺延且 stale 清除 ----------


def test_publisher_renew_extends_and_clears_stale(client, session):
    publisher = uuid.uuid4()
    item = make_item(
        session,
        now=T0 - timedelta(days=100),
        updated_at=T0 - timedelta(days=100),
        valid_until=T0 + timedelta(days=5),
        publisher_type="member",
        publisher_id=publisher,
        stale=True,
    )
    session.commit()
    old_valid_until = item.valid_until

    resp = _post(client, item.id, days=60, operator_id=publisher, operator_type="member")
    assert resp.status_code == 200
    body = resp.json()
    assert body["renew_count"] == 1
    assert body["stale"] is False
    assert datetime.fromisoformat(body["valid_until"]) == old_valid_until + timedelta(days=60)

    fresh = session.get(SdItem, item.id)
    session.refresh(fresh)
    assert fresh.valid_until == old_valid_until + timedelta(days=60)
    assert fresh.stale is False
    assert fresh.updated_at == T0
    assert fresh.status == "published"

    logs = session.execute(select(SdItemRenewal)).scalars().all()
    assert len(logs) == 1
    assert logs[0].days == 60
    assert logs[0].previous_valid_until == old_valid_until
    assert logs[0].new_valid_until == fresh.valid_until
    assert logs[0].operator_id == publisher


def test_owner_employee_can_renew(client, session):
    owner = uuid.uuid4()
    item = make_item(
        session,
        valid_until=T0 + timedelta(days=5),
        publisher_type="member",
        owner_employee_id=owner,
    )
    session.commit()
    resp = _post(client, item.id, days=90, operator_id=owner, operator_type="employee")
    assert resp.status_code == 200
    assert resp.json()["renew_count"] == 1


def test_stranger_forbidden(client, session):
    item = make_item(session, valid_until=T0 + timedelta(days=5))
    session.commit()
    resp = _post(client, item.id)
    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


def test_member_id_matching_other_publisher_forbidden(client, session):
    """employee 发布人 id 相同但身份类型为 member：不算发布人。"""

    publisher = uuid.uuid4()
    item = make_item(
        session, valid_until=T0 + timedelta(days=5), publisher_id=publisher
    )
    session.commit()
    resp = _post(client, item.id, operator_id=publisher, operator_type="member")
    assert resp.status_code == 403


# ---------- 验收标准 3：第 4 次续期 422 ----------


def test_fourth_renewal_returns_422(client, session):
    publisher = uuid.uuid4()
    item = make_item(
        session, valid_until=T0 + timedelta(days=5), publisher_id=publisher
    )
    session.commit()
    expected = item.valid_until
    for days in (30, 60, 90):
        resp = _post(client, item.id, days=days, operator_id=publisher)
        assert resp.status_code == 200
        expected = expected + timedelta(days=days)
        assert datetime.fromisoformat(resp.json()["valid_until"]) == expected

    fourth = _post(client, item.id, days=30, operator_id=publisher)
    assert fourth.status_code == 422
    assert fourth.json()["code"] == "renew_limit_reached"

    fresh = session.get(SdItem, item.id)
    session.refresh(fresh)
    assert fresh.renew_count == 3
    assert fresh.valid_until == expected  # 第 4 次失败不改数据


def test_invalid_days_422(client, session):
    publisher = uuid.uuid4()
    item = make_item(
        session, valid_until=T0 + timedelta(days=5), publisher_id=publisher
    )
    session.commit()
    resp = _post(client, item.id, days=45, operator_id=publisher)
    assert resp.status_code == 422


def test_not_found_and_deleted_404(client, session):
    resp = _post(client, uuid.uuid4())
    assert resp.status_code == 404

    item = make_item(session, valid_until=T0 + timedelta(days=5), deleted_at=T0)
    session.commit()
    assert _post(client, item.id).status_code == 404


def test_draft_and_closed_not_renewable(client, session):
    draft = make_item(session, status="draft")
    closed = make_item(session, status="closed", close_reason="expired", valid_until=None)
    session.commit()
    for item in (draft, closed):
        resp = _post(client, item.id, operator_id=item.publisher_id)
        assert resp.status_code == 422
        assert resp.json()["code"] == "not_published"


# ---------- 续期与到期提醒的联动（实现假设：按周期重新提醒） ----------


def test_renewed_item_reminded_again_in_new_cycle(client, session, engine, session_factory):
    publisher = uuid.uuid4()
    item = make_item(
        session,
        valid_until=T0 + timedelta(days=3),
        publisher_id=publisher,
        expiry_reminded_at=T0 - timedelta(days=1),
    )
    session.commit()

    resp = _post(client, item.id, days=30, operator_id=publisher)
    assert resp.status_code == 200
    new_valid_until = item.valid_until + timedelta(days=30)

    # 新周期进入 7 天窗口前一天：不提醒
    before_window = new_valid_until - timedelta(days=8)
    assert (
        run_validity_job(engine, session_factory, now=before_window).reminded_count == 0
    )
    # 进入新周期 7 天窗口：再次提醒（上一周期的提醒不阻塞新周期）
    in_window = new_valid_until - timedelta(days=7)
    assert run_validity_job(engine, session_factory, now=in_window).reminded_count == 1