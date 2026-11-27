"""数据库层约束测试：CHECK / 唯一索引 / 外键级联兜底业务规则。"""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from helpers import ORG_ID, SITE_ID, T0, make_item
from sqlalchemy.exc import IntegrityError

from app.models.notification import Notification
from app.models.sd_item import SdItem
from app.models.sd_item_renewal import SdItemRenewal


def test_published_requires_valid_until(session):
    with pytest.raises(IntegrityError):
        make_item(session, valid_until=None)
    session.rollback()


def test_closed_requires_reason_and_vice_versa(session):
    with pytest.raises(IntegrityError):
        make_item(session, status="closed", close_reason=None, valid_until=None)
    session.rollback()
    with pytest.raises(IntegrityError):
        make_item(session, status="published", close_reason="expired")
    session.rollback()


def test_invalid_status_rejected(session):
    with pytest.raises(IntegrityError):
        make_item(session, status="archived")
    session.rollback()


def test_invalid_close_reason_rejected(session):
    with pytest.raises(IntegrityError):
        make_item(session, status="closed", close_reason="whatever", valid_until=None)
    session.rollback()


def test_renew_count_capped_at_3(session):
    with pytest.raises(IntegrityError):
        make_item(session, renew_count=4)
    session.rollback()


def test_invalid_publisher_type_rejected(session):
    with pytest.raises(IntegrityError):
        make_item(session, publisher_type="robot")
    session.rollback()


def test_renewal_days_whitelist(session):
    item = make_item(session)
    session.flush()
    session.add(
        SdItemRenewal(
            org_id=ORG_ID,
            site_id=SITE_ID,
            created_at=T0,
            updated_at=T0,
            item_id=item.id,
            days=15,
            previous_valid_until=T0,
            new_valid_until=T0 + timedelta(days=15),
            operator_id=uuid.uuid4(),
            operator_type="employee",
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_renewal_forward_only(session):
    item = make_item(session)
    session.flush()
    session.add(
        SdItemRenewal(
            org_id=ORG_ID,
            site_id=SITE_ID,
            created_at=T0,
            updated_at=T0,
            item_id=item.id,
            days=30,
            previous_valid_until=T0,
            new_valid_until=T0 - timedelta(days=1),
            operator_id=uuid.uuid4(),
            operator_type="employee",
        )
    )
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def _reminder(item, **overrides):
    defaults = dict(
        org_id=ORG_ID,
        site_id=SITE_ID,
        created_at=T0,
        updated_at=T0,
        recipient_type=item.publisher_type,
        recipient_id=item.publisher_id,
        channel="in_app" if item.publisher_type == "employee" else "miniapp_subscription",
        kind="expiry_reminder",
        item_id=item.id,
        expiry_cycle=item.valid_until,
    )
    defaults.update(overrides)
    return Notification(**defaults)


def test_reminder_unique_per_cycle(session):
    item = make_item(session, valid_until=T0 + timedelta(days=3))
    session.add(_reminder(item))
    session.flush()
    session.add(_reminder(item))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_reminder_new_cycle_allowed(session):
    item = make_item(session, valid_until=T0 + timedelta(days=3))
    session.add(_reminder(item))
    session.flush()
    session.add(_reminder(item, expiry_cycle=item.valid_until + timedelta(days=30)))
    session.flush()  # 新周期允许再提醒


def test_channel_must_match_recipient_type(session):
    item = make_item(session)  # employee
    session.add(_reminder(item, channel="miniapp_subscription"))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_reminder_requires_cycle(session):
    item = make_item(session)
    session.add(_reminder(item, expiry_cycle=None))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_cascade_delete_item(session):
    item = make_item(session, valid_until=T0 + timedelta(days=3))
    session.add(_reminder(item))
    session.add(
        SdItemRenewal(
            org_id=ORG_ID,
            site_id=SITE_ID,
            created_at=T0,
            updated_at=T0,
            item_id=item.id,
            days=30,
            previous_valid_until=item.valid_until,
            new_valid_until=item.valid_until + timedelta(days=30),
            operator_id=uuid.uuid4(),
            operator_type="employee",
        )
    )
    session.flush()
    session.delete(item)
    session.flush()
    assert session.query(Notification).count() == 0
    assert session.query(SdItemRenewal).count() == 0
    assert session.query(SdItem).count() == 0