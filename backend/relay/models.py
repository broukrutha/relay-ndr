"""Persistence model.

Key invariants enforced by the database, not only by application code:
- one NDR row per (tenant, ndr_id); later attempts on the same AWB get new rows
- one conversation per NDR
- one write action per (tenant, NDR, proposal version, kind)
- at most one live (not failed/cancelled) action per (NDR, kind)
- every action has a unique, persistent idempotency key
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JsonType = JSON().with_variant(JSONB(), "postgresql")

LIVE_ACTION_STATUSES = ("pending", "in_flight", "uncertain", "acknowledged", "verified")
TERMINAL_ACTION_STATUSES = ("verified", "failed", "cancelled")


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    key_fingerprint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    tms_key_enc: Mapped[str] = mapped_column(Text, nullable=False)
    key_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Ndr(Base):
    __tablename__ = "ndrs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ndr_id", name="uq_ndrs_tenant_ndr"),
        Index("ix_ndrs_tenant_awb", "tenant_id", "awb"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    ndr_id: Mapped[str] = mapped_column(String(80), nullable=False)
    awb: Mapped[str] = mapped_column(String(80), nullable=False)
    brand: Mapped[str | None] = mapped_column(String(120))
    reason_code: Mapped[str] = mapped_column(String(60), nullable=False)
    courier_remark: Mapped[str | None] = mapped_column(Text)
    attempt_no: Mapped[int | None] = mapped_column(Integer)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payment_mode: Mapped[str | None] = mapped_column(String(20))
    cod_amount: Mapped[float | None] = mapped_column()
    preferred_language: Mapped[str | None] = mapped_column(String(20))
    pii_enc: Mapped[str | None] = mapped_column(Text)
    tms_status: Mapped[str | None] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="poll")
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("ndr_pk", name="uq_conversations_ndr"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False, index=True)
    ndr_pk: Mapped[uuid.UUID] = mapped_column(ForeignKey("ndrs.id"), nullable=False)
    state: Mapped[str] = mapped_column(String(30), nullable=False)
    language: Mapped[str] = mapped_column(String(20), nullable=False)
    draft: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    proposal_date: Mapped[date | None] = mapped_column(Date)
    proposal_slot: Mapped[str | None] = mapped_column(String(20))
    opted_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    human_takeover: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    escalation_reason: Mapped[str | None] = mapped_column(String(80))
    unclear_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reminder_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_customer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_bot_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(20), nullable=False)  # customer | bot | agent | system
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str | None] = mapped_column(String(20))
    template: Mapped[str | None] = mapped_column(String(60))  # policy template used for bot messages
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Action(Base):
    """Transactional outbox row for one logical TMS write."""

    __tablename__ = "actions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "ndr_pk", "proposal_version", "kind", name="uq_actions_proposal"),
        Index(
            "uq_actions_live_per_ndr",
            "ndr_pk",
            "kind",
            unique=True,
            postgresql_where=text("status IN ('pending','in_flight','uncertain','acknowledged','verified')"),
        ),
        Index("ix_actions_due", "status", "next_attempt_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"))
    ndr_pk: Mapped[uuid.UUID] = mapped_column(ForeignKey("ndrs.id"), nullable=False)
    awb: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    proposal_version: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None] = mapped_column(String(80))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(200))
    last_http_status: Mapped[int | None] = mapped_column(Integer)
    evidence: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    escalated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    customer_notified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base):
    """Append-only audit trail. Details never contain message text or PII."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_ndr_time", "ndr_pk", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    ndr_pk: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ndrs.id"))
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"))
    action_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("actions.id"))
    kind: Mapped[str] = mapped_column(String(60), nullable=False)
    actor: Mapped[str] = mapped_column(String(20), nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
