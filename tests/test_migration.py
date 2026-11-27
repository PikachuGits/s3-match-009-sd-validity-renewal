"""迁移测试：upgrade / downgrade 往返、零漂移、结构符合工单。"""

from __future__ import annotations

import pytest
from alembic import command
from helpers import make_item
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.pool import NullPool

DELIVERY_TABLES = {"sd_item", "sd_item_renewal", "notification", "job_lease", "job_run"}
BUSINESS_TABLES = {"sd_item", "sd_item_renewal", "notification"}
COMMON_COLUMNS = {
    "id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at",
}
EXPECTED_CHECKS = {
    "sd_item": {
        "ck_sd_item_item_type",
        "ck_sd_item_publisher_type",
        "ck_sd_item_status",
        "ck_sd_item_close_reason",
        "ck_sd_item_closed_with_reason",
        "ck_sd_item_published_valid_until",
        "ck_sd_item_renew_count",
    },
    "sd_item_renewal": {
        "ck_sd_item_renewal_days",
        "ck_sd_item_renewal_operator_type",
        "ck_sd_item_renewal_forward_only",
    },
    "notification": {
        "ck_notification_recipient_type",
        "ck_notification_channel",
        "ck_notification_kind",
        "ck_notification_recipient_channel",
        "ck_notification_reminder_cycle",
    },
}
EXPECTED_INDEXES = {
    "sd_item": {"ix_sd_item_published_valid_until", "ix_sd_item_published_updated_at"},
    "sd_item_renewal": {"ix_sd_item_renewal_item_id"},
    "notification": {"uq_notification_reminder_per_cycle", "ix_notification_recipient"},
    "job_run": {"ix_job_run_job_name"},
}


def test_upgrade_creates_delivery_tables(engine):
    names = set(inspect(engine).get_table_names())
    assert DELIVERY_TABLES <= names


@pytest.mark.parametrize("table", sorted(BUSINESS_TABLES))
def test_common_columns_present(engine, table):
    columns = {c["name"]: c for c in inspect(engine).get_columns(table)}
    assert COMMON_COLUMNS <= set(columns)
    for name in ("id", "org_id", "site_id", "created_at", "updated_at"):
        assert columns[name]["nullable"] is False
    for name in ("created_by", "deleted_at"):
        assert columns[name]["nullable"] is True


def test_roundtrip_upgrade_downgrade_upgrade(roundtrip_config, roundtrip_database_url):
    eng = create_engine(roundtrip_database_url, poolclass=NullPool, future=True)
    try:
        command.upgrade(roundtrip_config, "head")
        assert DELIVERY_TABLES <= set(inspect(eng).get_table_names())

        command.downgrade(roundtrip_config, "base")
        assert not (DELIVERY_TABLES & set(inspect(eng).get_table_names()))

        command.upgrade(roundtrip_config, "head")
        assert DELIVERY_TABLES <= set(inspect(eng).get_table_names())
    finally:
        eng.dispose()


def test_downgrade_on_suite_db_then_reupgrade(alembic_config, engine):
    command.downgrade(alembic_config, "base")
    assert not (DELIVERY_TABLES & set(inspect(engine).get_table_names()))
    command.upgrade(alembic_config, "head")
    assert DELIVERY_TABLES <= set(inspect(engine).get_table_names())


def test_no_autogenerate_drift(alembic_config):
    """模型 metadata 与迁移 DDL 完全一致（alembic check 无差异即通过）。"""

    command.check(alembic_config)


@pytest.mark.parametrize("table", sorted(EXPECTED_CHECKS))
def test_check_constraints_named(engine, table):
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid = CAST(:table AS regclass) AND contype = 'c'"
            ),
            {"table": table},
        ).scalars()
    assert EXPECTED_CHECKS[table] <= set(rows)


@pytest.mark.parametrize("table", sorted(EXPECTED_INDEXES))
def test_indexes_present(engine, table):
    names = {ix["name"] for ix in inspect(engine).get_indexes(table)}
    assert EXPECTED_INDEXES[table] <= names


def test_reminder_index_is_partial_unique(engine):
    indexes = {
        ix["name"]: ix for ix in inspect(engine).get_indexes("notification")
    }
    ix = indexes["uq_notification_reminder_per_cycle"]
    assert ix["unique"] is True
    assert ix["column_names"] == ["item_id", "expiry_cycle"]
    assert "expiry_reminder" in str(ix["dialect_options"]["postgresql_where"])


def test_foreign_key_delete_rules(engine):
    for table in ("sd_item_renewal", "notification"):
        fks = inspect(engine).get_foreign_keys(table)
        assert fks[0]["referred_table"] == "sd_item"
        assert fks[0]["options"].get("ondelete") == "CASCADE"


def test_jsonb_payload(engine):
    columns = {c["name"]: c for c in inspect(engine).get_columns("notification")}
    assert columns["payload"]["type"].__class__.__name__ == "JSONB"
    assert columns["payload"]["nullable"] is False


def test_migration_head_smoke_insert(session):
    item = make_item(session)
    session.commit()
    assert item.id is not None