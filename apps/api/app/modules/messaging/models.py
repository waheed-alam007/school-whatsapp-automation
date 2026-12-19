import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class MessageTemplate(Base):
    __tablename__ = "message_templates"
    __table_args__ = (
        UniqueConstraint("school_id", "id", name="uq_message_templates_school_id_id"),
        UniqueConstraint(
            "school_id", "intent", "language", name="uq_message_templates_school_intent_language"
        ),
        UniqueConstraint(
            "school_id",
            "wa_template_name",
            "language",
            name="uq_message_templates_school_name_language",
        ),
        CheckConstraint(
            "intent IN ("
            "'notice', 'homework', 'attendance_absent', 'fee_due', 'exam_reminder', "
            "'result_published', 'admission_followup', 'admission_form', 'staff_alert'"
            ")",
            name="ck_message_templates_intent",
        ),
        CheckConstraint("status IN ('approved')", name="ck_message_templates_status"),
        ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_message_templates_school_id",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    school_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    intent: Mapped[str] = mapped_column(Text, nullable=False)
    wa_template_name: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WaContact(Base):
    __tablename__ = "wa_contacts"
    __table_args__ = (
        UniqueConstraint("school_id", "id", name="uq_wa_contacts_school_id_id"),
        UniqueConstraint("school_id", "wa_id", name="uq_wa_contacts_school_id_wa_id"),
        CheckConstraint(
            "opt_in_source IS NULL OR opt_in_source IN ('inbound_message')",
            name="ck_wa_contacts_opt_in_source",
        ),
        ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_wa_contacts_school_id",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    school_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    wa_id: Mapped[str] = mapped_column(Text, nullable=False)
    phone_e164: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    whatsapp_opt_in_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    opt_in_source: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class OutboundMessage(Base):
    __tablename__ = "outbound_messages"
    __table_args__ = (
        UniqueConstraint("school_id", "id", name="uq_outbound_messages_school_id_id"),
        UniqueConstraint(
            "school_id", "idempotency_key", name="uq_outbound_messages_school_idempotency_key"
        ),
        UniqueConstraint("provider_message_id", name="uq_outbound_messages_provider_message_id"),
        CheckConstraint("mode IN ('session', 'template')", name="ck_outbound_messages_mode"),
        CheckConstraint(
            "status IN ("
            "'queued', 'sending', 'retry_wait', 'sent', 'delivered', 'read', 'failed', 'cancelled'"
            ")",
            name="ck_outbound_messages_status",
        ),
        ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_outbound_messages_school_id",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_outbound_messages_status_next_retry_at",
            "status",
            "next_retry_at",
            postgresql_where=text("status IN ('queued', 'retry_wait')"),
        ),
        Index(
            "ix_outbound_messages_school_source",
            "school_id",
            "source_module",
            "source_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    school_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    source_module: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    to_e164: Mapped[str] = mapped_column(Text, nullable=False)
    wa_id: Mapped[str] = mapped_column(Text, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    template_intent: Mapped[str | None] = mapped_column(Text, nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class InboundMessage(Base):
    __tablename__ = "inbound_messages"
    __table_args__ = (
        UniqueConstraint("school_id", "id", name="uq_inbound_messages_school_id_id"),
        UniqueConstraint("provider_message_id", name="uq_inbound_messages_provider_message_id"),
        ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_inbound_messages_school_id",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_inbound_messages_school_wa_received",
            "school_id",
            "wa_id",
            "received_at",
            postgresql_ops={"received_at": "DESC"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    school_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    provider_message_id: Mapped[str] = mapped_column(Text, nullable=False)
    wa_id: Mapped[str] = mapped_column(Text, nullable=False)
    phone_e164: Mapped[str | None] = mapped_column(Text, nullable=True)
    body: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("provider_event_key", name="uq_webhook_events_provider_event_key"),
        CheckConstraint(
            "processing_status IN ('pending', 'processed', 'ignored')",
            name="ck_webhook_events_processing_status",
        ),
        ForeignKeyConstraint(
            ["school_id"],
            ["schools.id"],
            name="fk_webhook_events_school_id",
            ondelete="RESTRICT",
        ),
        Index("ix_webhook_events_processing_status_created_at", "processing_status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    school_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    provider_event_key: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    processing_status: Mapped[str] = mapped_column(Text, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
