"""每日有效期任务：到期提醒 / 自动关闭 / stale 标记，数据库租约保证单实例。

流程：
1. 独立连接上原子抢占租约（job_lease UPSERT，仅过期租约可被抢占）；
   抢不到直接返回 None（另一实例在跑）。
2. 业务事务内依次执行：
   a. 关闭过期：published 且 valid_until < now → closed / close_reason=expired；
   b. 到期提醒：published 且 now < valid_until <= now+7天 且本周期未提醒 →
      员工发布人写站内通知；会员发布人经小程序订阅消息接口桩送达并留痕；
   c. stale：published 且 updated_at <= now-90天 且未标记 → stale=true。
   维护性写入不推进 updated_at（见 sd_item 模块注释）。
3. 记录 job_run 流水，提交，最终释放租约（异常时租约到期自然失效）。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.clients.miniapp_notify import (
    EXPIRY_TEMPLATE_KEY,
    MiniappNotifier,
    StubMiniappNotifier,
)
from app.models.job import JobRun
from app.models.notification import Notification
from app.models.sd_item import REMIND_WINDOW_DAYS, STALE_AFTER_DAYS, SdItem

JOB_NAME = "sd_item_validity_daily"
DEFAULT_LEASE_TTL = timedelta(minutes=30)

_ACQUIRE_SQL = text(
    """
    INSERT INTO job_lease (job_name, holder_id, acquired_at, expires_at)
    VALUES (:job_name, :holder_id, :now, :expires_at)
    ON CONFLICT (job_name) DO UPDATE
    SET holder_id = EXCLUDED.holder_id,
        acquired_at = EXCLUDED.acquired_at,
        expires_at = EXCLUDED.expires_at
    WHERE job_lease.expires_at < :now
    RETURNING holder_id
    """
)

_RELEASE_SQL = text(
    "DELETE FROM job_lease WHERE job_name = :job_name AND holder_id = :holder_id"
)


def try_acquire_lease(
    engine: Engine,
    *,
    holder_id: uuid.UUID,
    now: datetime,
    ttl: timedelta = DEFAULT_LEASE_TTL,
    job_name: str = JOB_NAME,
) -> bool:
    """原子抢占：拿到返回 True；被他人持有且未过期返回 False。"""

    with engine.connect() as connection:
        row = connection.execute(
            _ACQUIRE_SQL,
            {
                "job_name": job_name,
                "holder_id": holder_id,
                "now": now,
                "expires_at": now + ttl,
            },
        ).first()
        connection.commit()
    return row is not None


def release_lease(
    engine: Engine, *, holder_id: uuid.UUID, job_name: str = JOB_NAME
) -> None:
    with engine.connect() as connection:
        connection.execute(_RELEASE_SQL, {"job_name": job_name, "holder_id": holder_id})
        connection.commit()


@dataclass(frozen=True)
class JobResult:
    holder_id: uuid.UUID
    reminded_count: int
    closed_count: int
    stale_count: int
    run_id: uuid.UUID


def run_validity_job(
    engine: Engine,
    session_factory: sessionmaker[Session],
    *,
    now: datetime,
    notifier: MiniappNotifier | None = None,
    lease_ttl: timedelta = DEFAULT_LEASE_TTL,
) -> JobResult | None:
    """执行一次每日任务；租约被他人持有时返回 None。"""

    holder_id = uuid.uuid4()
    if not try_acquire_lease(engine, holder_id=holder_id, now=now, ttl=lease_ttl):
        return None

    notifier = notifier if notifier is not None else StubMiniappNotifier()
    session = session_factory()
    try:
        closed = _close_expired(session, now=now)
        reminded = _remind_expiring(session, now=now, notifier=notifier)
        staled = _mark_stale(session, now=now)

        run = JobRun(
            job_name=JOB_NAME,
            holder_id=holder_id,
            started_at=now,
            finished_at=now,
            reminded_count=reminded,
            closed_count=closed,
            stale_count=staled,
        )
        session.add(run)
        session.flush()
        result = JobResult(
            holder_id=holder_id,
            reminded_count=reminded,
            closed_count=closed,
            stale_count=staled,
            run_id=run.id,
        )
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        release_lease(engine, holder_id=holder_id)


def _published_alive():
    return select(SdItem).where(SdItem.status == "published", SdItem.deleted_at.is_(None))


def _close_expired(session: Session, *, now: datetime) -> int:
    items = (
        session.execute(_published_alive().where(SdItem.valid_until < now).with_for_update())
        .scalars()
        .all()
    )
    for item in items:
        item.status = "closed"
        item.close_reason = "expired"
        # 维护性写入：不推进 updated_at
    session.flush()
    return len(items)


def _remind_expiring(
    session: Session, *, now: datetime, notifier: MiniappNotifier
) -> int:
    window_end = now + timedelta(days=REMIND_WINDOW_DAYS)
    items = (
        session.execute(
            _published_alive()
            .where(
                SdItem.valid_until > now,
                SdItem.valid_until <= window_end,
                SdItem.expiry_reminded_at.is_(None),
            )
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for item in items:
        payload = {
            "item_id": str(item.id),
            "title": item.title,
            "valid_until": item.valid_until.isoformat(),
            "renew_path": f"/api/sd/items/{item.id}/renew",
        }
        sent_at = None
        external_id = None
        if item.publisher_type == "employee":
            channel = "in_app"
        else:
            channel = "miniapp_subscription"
            receipt = notifier.send_subscription(
                member_id=item.publisher_id,
                template_key=EXPIRY_TEMPLATE_KEY,
                payload=payload,
                now=now,
            )
            sent_at = receipt.accepted_at
            external_id = receipt.external_id
        session.add(
            Notification(
                org_id=item.org_id,
                site_id=item.site_id,
                created_at=now,
                updated_at=now,
                recipient_type=item.publisher_type,
                recipient_id=item.publisher_id,
                channel=channel,
                kind="expiry_reminder",
                item_id=item.id,
                expiry_cycle=item.valid_until,
                payload=payload,
                sent_at=sent_at,
                external_id=external_id,
            )
        )
        item.expiry_reminded_at = now  # 本周期只提醒一次；不推进 updated_at
    session.flush()
    return len(items)


def _mark_stale(session: Session, *, now: datetime) -> int:
    cutoff = now - timedelta(days=STALE_AFTER_DAYS)
    items = (
        session.execute(
            _published_alive()
            .where(SdItem.updated_at <= cutoff, SdItem.stale.is_(False))
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for item in items:
        item.stale = True  # 不推进 updated_at
    session.flush()
    return len(items)