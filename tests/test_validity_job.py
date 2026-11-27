"""冻结时间驱动的每日任务测试（验收标准 1 / 2 + stale + 租约）。"""

from __future__ import annotations

import uuid
from datetime import timedelta

from helpers import T0, make_item
from sqlalchemy import select

from app.clients.miniapp_notify import StubMiniappNotifier
from app.models.job import JobLease, JobRun
from app.models.notification import Notification
from app.models.sd_item import SdItem
from app.tasks.validity_job import (
    JOB_NAME,
    release_lease,
    run_validity_job,
    try_acquire_lease,
)


def _run(engine, session_factory, now, notifier=None):
    return run_validity_job(engine, session_factory, now=now, notifier=notifier)


def _notifications(session):
    return session.execute(select(Notification)).scalars().all()


def _reload(session, item):
    session.expire_all()
    return session.get(SdItem, item.id)


# ---------- 验收标准 1：到期前 7 天提醒一次且不重复 ----------


def test_remind_at_7_day_boundary_once_and_no_repeat(engine, session_factory, session):
    publisher = uuid.uuid4()
    item = make_item(
        session,
        now=T0 - timedelta(days=23),
        valid_until=T0 + timedelta(days=7),
        publisher_id=publisher,
    )
    session.commit()

    notifier = StubMiniappNotifier()
    first = _run(engine, session_factory, T0, notifier)
    assert first.reminded_count == 1

    notes = _notifications(session)
    assert len(notes) == 1
    assert notes[0].recipient_id == publisher
    assert notes[0].channel == "in_app"
    assert notes[0].kind == "expiry_reminder"
    assert notes[0].expiry_cycle == item.valid_until
    assert notifier.calls == []  # 员工发布：只走站内通知，不调会员订阅消息

    # 同一天重跑、次日再跑：均不重复提醒
    second = _run(engine, session_factory, T0 + timedelta(hours=6), notifier)
    third = _run(engine, session_factory, T0 + timedelta(days=1), notifier)
    assert second.reminded_count == 0
    assert third.reminded_count == 0
    assert len(_notifications(session)) == 1
    assert _reload(session, item).status == "published"


def test_member_item_reminded_via_stub(engine, session_factory, session):
    member = uuid.uuid4()
    make_item(
        session,
        now=T0 - timedelta(days=25),
        valid_until=T0 + timedelta(days=5),
        publisher_type="member",
        publisher_id=member,
    )
    session.commit()

    notifier = StubMiniappNotifier()
    result = _run(engine, session_factory, T0, notifier)
    assert result.reminded_count == 1
    assert len(notifier.calls) == 1
    assert notifier.calls[0]["member_id"] == member

    notes = _notifications(session)
    assert len(notes) == 1
    assert notes[0].channel == "miniapp_subscription"
    assert notes[0].recipient_type == "member"
    assert notes[0].external_id.startswith("stub-")
    assert notes[0].sent_at == T0

    _run(engine, session_factory, T0 + timedelta(days=1), notifier)
    assert len(notifier.calls) == 1  # 不重复送达


def test_no_reminder_outside_window(engine, session_factory, session):
    make_item(session, valid_until=T0 + timedelta(days=7, seconds=1))
    make_item(session, valid_until=T0 + timedelta(days=30))
    session.commit()
    result = _run(engine, session_factory, T0)
    assert result.reminded_count == 0
    assert _notifications(session) == []


def test_soft_deleted_and_draft_and_closed_skipped(engine, session_factory, session):
    make_item(session, valid_until=T0 + timedelta(days=3), deleted_at=T0)
    make_item(session, status="draft")
    make_item(session, status="closed", close_reason="manual", valid_until=None)
    session.commit()
    result = _run(engine, session_factory, T0)
    assert result.reminded_count == 0
    assert result.closed_count == 0


# ---------- 验收标准 2：到期次日 closed 且 close_reason=expired ----------


def test_expired_item_closed_next_day(engine, session_factory, session):
    item = make_item(session, now=T0 - timedelta(days=30), valid_until=T0 - timedelta(hours=14))
    session.commit()

    result = _run(engine, session_factory, T0)  # 到期次日的例行运行
    assert result.closed_count == 1
    fresh = _reload(session, item)
    assert fresh.status == "closed"
    assert fresh.close_reason == "expired"
    # 已过期条目不再发提醒
    assert result.reminded_count == 0
    assert _notifications(session) == []


def test_not_yet_expired_untouched(engine, session_factory, session):
    item = make_item(session, valid_until=T0 + timedelta(seconds=1))
    session.commit()
    result = _run(engine, session_factory, T0)
    assert result.closed_count == 0
    assert _reload(session, item).status == "published"


def test_close_is_idempotent(engine, session_factory, session):
    make_item(session, now=T0 - timedelta(days=30), valid_until=T0 - timedelta(days=1))
    session.commit()
    assert _run(engine, session_factory, T0).closed_count == 1
    assert _run(engine, session_factory, T0 + timedelta(days=1)).closed_count == 0


# ---------- stale：90 天未更新 ----------


def test_stale_after_90_days(engine, session_factory, session):
    old = make_item(
        session,
        now=T0 - timedelta(days=120),
        updated_at=T0 - timedelta(days=90),
        valid_until=T0 + timedelta(days=60),
    )
    recent = make_item(
        session,
        now=T0 - timedelta(days=80),
        updated_at=T0 - timedelta(days=80),
        valid_until=T0 + timedelta(days=60),
    )
    session.commit()

    result = _run(engine, session_factory, T0)
    assert result.stale_count == 1
    assert _reload(session, old).stale is True
    assert _reload(session, recent).stale is False

    # 重跑不重复计数
    assert _run(engine, session_factory, T0 + timedelta(days=1)).stale_count == 0


def test_reminder_does_not_reset_staleness(engine, session_factory, session):
    """提醒是维护性写入，不推进 updated_at：同一次运行里既提醒又标 stale。"""

    item = make_item(
        session,
        now=T0 - timedelta(days=100),
        updated_at=T0 - timedelta(days=100),
        valid_until=T0 + timedelta(days=3),
    )
    session.commit()

    result = _run(engine, session_factory, T0)
    assert result.reminded_count == 1
    assert result.stale_count == 1
    fresh = _reload(session, item)
    assert fresh.stale is True
    assert fresh.updated_at == T0 - timedelta(days=100)
    assert fresh.expiry_reminded_at == T0


# ---------- 数据库租约：单实例 ----------


def test_lease_blocks_second_instance(engine, session_factory, session):
    make_item(session, valid_until=T0 + timedelta(days=3))
    session.commit()

    holder = uuid.uuid4()
    assert try_acquire_lease(engine, holder_id=holder, now=T0) is True
    try:
        assert _run(engine, session_factory, T0) is None  # 租约被持有，直接跳过
        assert _notifications(session) == []
    finally:
        release_lease(engine, holder_id=holder)

    assert _run(engine, session_factory, T0).reminded_count == 1


def test_expired_lease_can_be_taken_over(engine, session_factory, session):
    make_item(session, valid_until=T0 + timedelta(days=3))
    session.commit()

    stale_holder = uuid.uuid4()
    assert try_acquire_lease(engine, holder_id=stale_holder, now=T0 - timedelta(hours=2)) is True
    # 默认 TTL 30 分钟，2 小时前的租约已过期，可被抢占
    result = _run(engine, session_factory, T0)
    assert result is not None
    assert result.reminded_count == 1

    lease = session.get(JobLease, JOB_NAME)
    assert lease is None  # 运行结束释放租约


def test_lease_released_after_run(engine, session_factory, session):
    make_item(session, valid_until=T0 + timedelta(days=3))
    session.commit()
    first = _run(engine, session_factory, T0)
    assert first is not None
    assert session.get(JobLease, JOB_NAME) is None
    assert _run(engine, session_factory, T0 + timedelta(minutes=1)) is not None


def test_job_run_recorded(engine, session_factory, session):
    make_item(session, now=T0 - timedelta(days=30), valid_until=T0 - timedelta(days=1))
    make_item(session, valid_until=T0 + timedelta(days=2))
    session.commit()

    result = _run(engine, session_factory, T0)
    run = session.get(JobRun, result.run_id)
    assert run.job_name == JOB_NAME
    assert run.holder_id == result.holder_id
    assert run.closed_count == 1
    assert run.reminded_count == 1