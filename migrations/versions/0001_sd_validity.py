"""S3-MATCH-009 供需有效期、到期提醒与续期：初始表结构。

Revision ID: 0001_sd_validity
Revises:
Create Date: 2026-11-27
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_sd_validity"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sd_item",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("item_type", sa.String(16), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("publisher_type", sa.String(16), nullable=False),
        sa.Column("publisher_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_employee_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("status", sa.String(16), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("close_reason", sa.String(16), nullable=True),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stale", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("renew_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("expiry_reminded_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("item_type IN ('supply', 'demand')", name="ck_sd_item_item_type"),
        sa.CheckConstraint(
            "publisher_type IN ('employee', 'member')", name="ck_sd_item_publisher_type"
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'closed')", name="ck_sd_item_status"
        ),
        sa.CheckConstraint(
            "close_reason IS NULL OR close_reason IN ('expired', 'manual', 'withdrawn')",
            name="ck_sd_item_close_reason",
        ),
        sa.CheckConstraint(
            "(status = 'closed' AND close_reason IS NOT NULL)"
            " OR (status <> 'closed' AND close_reason IS NULL)",
            name="ck_sd_item_closed_with_reason",
        ),
        sa.CheckConstraint(
            "status <> 'published' OR valid_until IS NOT NULL",
            name="ck_sd_item_published_valid_until",
        ),
        sa.CheckConstraint(
            "renew_count >= 0 AND renew_count <= 3", name="ck_sd_item_renew_count"
        ),
    )
    op.create_index(
        "ix_sd_item_published_valid_until",
        "sd_item",
        ["valid_until"],
        postgresql_where=sa.text("status = 'published' AND deleted_at IS NULL"),
    )
    op.create_index(
        "ix_sd_item_published_updated_at",
        "sd_item",
        ["updated_at"],
        postgresql_where=sa.text("status = 'published' AND deleted_at IS NULL"),
    )

    op.create_table(
        "sd_item_renewal",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sd_item.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("days", sa.Integer(), nullable=False),
        sa.Column("previous_valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("new_valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("operator_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("operator_type", sa.String(16), nullable=False),
        sa.CheckConstraint("days IN (30, 60, 90)", name="ck_sd_item_renewal_days"),
        sa.CheckConstraint(
            "operator_type IN ('employee', 'member')",
            name="ck_sd_item_renewal_operator_type",
        ),
        sa.CheckConstraint(
            "new_valid_until > previous_valid_until",
            name="ck_sd_item_renewal_forward_only",
        ),
    )
    op.create_index("ix_sd_item_renewal_item_id", "sd_item_renewal", ["item_id"])

    op.create_table(
        "notification",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recipient_type", sa.String(16), nullable=False),
        sa.Column("recipient_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(32), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column(
            "item_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sd_item.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expiry_cycle", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("external_id", sa.String(64), nullable=True),
        sa.CheckConstraint(
            "recipient_type IN ('employee', 'member')",
            name="ck_notification_recipient_type",
        ),
        sa.CheckConstraint(
            "channel IN ('in_app', 'miniapp_subscription')",
            name="ck_notification_channel",
        ),
        sa.CheckConstraint("kind IN ('expiry_reminder')", name="ck_notification_kind"),
        sa.CheckConstraint(
            "(recipient_type = 'employee' AND channel = 'in_app')"
            " OR (recipient_type = 'member' AND channel = 'miniapp_subscription')",
            name="ck_notification_recipient_channel",
        ),
        sa.CheckConstraint(
            "kind <> 'expiry_reminder' OR expiry_cycle IS NOT NULL",
            name="ck_notification_reminder_cycle",
        ),
    )
    op.create_index(
        "uq_notification_reminder_per_cycle",
        "notification",
        ["item_id", "expiry_cycle"],
        unique=True,
        postgresql_where=sa.text("kind = 'expiry_reminder'"),
    )
    op.create_index(
        "ix_notification_recipient", "notification", ["recipient_type", "recipient_id"]
    )

    op.create_table(
        "job_lease",
        sa.Column("job_name", sa.String(64), primary_key=True),
        sa.Column("holder_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "job_run",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            primary_key=True,
        ),
        sa.Column("job_name", sa.String(64), nullable=False),
        sa.Column("holder_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reminded_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("closed_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("stale_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_index("ix_job_run_job_name", "job_run", ["job_name"])


def downgrade() -> None:
    op.drop_index("ix_job_run_job_name", table_name="job_run")
    op.drop_table("job_run")
    op.drop_table("job_lease")
    op.drop_index("ix_notification_recipient", table_name="notification")
    op.drop_index("uq_notification_reminder_per_cycle", table_name="notification")
    op.drop_table("notification")
    op.drop_index("ix_sd_item_renewal_item_id", table_name="sd_item_renewal")
    op.drop_table("sd_item_renewal")
    op.drop_index("ix_sd_item_published_updated_at", table_name="sd_item")
    op.drop_index("ix_sd_item_published_valid_until", table_name="sd_item")
    op.drop_table("sd_item")