"""create messaging tables

Revision ID: 0002_create_messaging_tables
Revises: 0001_create_schools
Create Date: 2026-12-19

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_create_messaging_tables"
down_revision: Union[str, Sequence[str], None] = "0001_create_schools"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TEMPLATE_INTENTS = (
    "notice",
    "homework",
    "attendance_absent",
    "fee_due",
    "exam_reminder",
    "result_published",
    "admission_followup",
    "admission_form",
    "staff_alert",
)
OUTBOUND_STATUSES = (
    "queued",
    "sending",
    "retry_wait",
    "sent",
    "delivered",
    "read",
    "failed",
    "cancelled",
)


def upgrade() -> None:
    op.create_table(
        "message_templates",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("intent", sa.Text(), nullable=False),
        sa.Column("wa_template_name", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "intent IN (" + ", ".join(f"'{intent}'" for intent in TEMPLATE_INTENTS) + ")",
            name="ck_message_templates_intent",
        ),
        sa.CheckConstraint("status IN ('approved')", name="ck_message_templates_status"),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_message_templates_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("school_id", "id", name="uq_message_templates_school_id_id"),
        sa.UniqueConstraint(
            "school_id", "intent", "language", name="uq_message_templates_school_intent_language"
        ),
        sa.UniqueConstraint(
            "school_id",
            "wa_template_name",
            "language",
            name="uq_message_templates_school_name_language",
        ),
    )

    op.create_table(
        "wa_contacts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("wa_id", sa.Text(), nullable=False),
        sa.Column("phone_e164", sa.Text(), nullable=True),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("whatsapp_opt_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opt_in_source", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "opt_in_source IS NULL OR opt_in_source IN ('inbound_message')",
            name="ck_wa_contacts_opt_in_source",
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_wa_contacts_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("school_id", "id", name="uq_wa_contacts_school_id_id"),
        sa.UniqueConstraint("school_id", "wa_id", name="uq_wa_contacts_school_id_wa_id"),
    )

    op.create_table(
        "outbound_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("source_module", sa.Text(), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("to_e164", sa.Text(), nullable=False),
        sa.Column("wa_id", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("template_intent", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_message_id", sa.Text(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("request_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("mode IN ('session', 'template')", name="ck_outbound_messages_mode"),
        sa.CheckConstraint(
            "status IN (" + ", ".join(f"'{status}'" for status in OUTBOUND_STATUSES) + ")",
            name="ck_outbound_messages_status",
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_outbound_messages_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("school_id", "id", name="uq_outbound_messages_school_id_id"),
        sa.UniqueConstraint(
            "school_id", "idempotency_key", name="uq_outbound_messages_school_idempotency_key"
        ),
        sa.UniqueConstraint("provider_message_id", name="uq_outbound_messages_provider_message_id"),
    )
    op.create_index(
        "ix_outbound_messages_status_next_retry_at",
        "outbound_messages",
        ["status", "next_retry_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('queued', 'retry_wait')"),
    )
    op.create_index(
        "ix_outbound_messages_school_source",
        "outbound_messages",
        ["school_id", "source_module", "source_id"],
        unique=False,
    )

    op.create_table(
        "inbound_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider_message_id", sa.Text(), nullable=False),
        sa.Column("wa_id", sa.Text(), nullable=False),
        sa.Column("phone_e164", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_inbound_messages_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("school_id", "id", name="uq_inbound_messages_school_id_id"),
        sa.UniqueConstraint("provider_message_id", name="uq_inbound_messages_provider_message_id"),
    )
    op.create_index(
        "ix_inbound_messages_school_wa_received",
        "inbound_messages",
        ["school_id", "wa_id", sa.text("received_at DESC")],
        unique=False,
    )

    op.create_table(
        "webhook_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("school_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("provider_event_key", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("processing_status", sa.Text(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "processing_status IN ('pending', 'processed', 'ignored')",
            name="ck_webhook_events_processing_status",
        ),
        sa.ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_webhook_events_school_id",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("provider_event_key", name="uq_webhook_events_provider_event_key"),
    )
    op.create_index(
        "ix_webhook_events_processing_status_created_at",
        "webhook_events",
        ["processing_status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_webhook_events_processing_status_created_at", table_name="webhook_events")
    op.drop_table("webhook_events")
    op.drop_index("ix_inbound_messages_school_wa_received", table_name="inbound_messages")
    op.drop_table("inbound_messages")
    op.drop_index("ix_outbound_messages_school_source", table_name="outbound_messages")
    op.drop_index("ix_outbound_messages_status_next_retry_at", table_name="outbound_messages")
    op.drop_table("outbound_messages")
    op.drop_table("wa_contacts")
    op.drop_table("message_templates")
