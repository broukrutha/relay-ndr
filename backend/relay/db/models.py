"""Persistence model.

Key invariants enforced by the database, not only by application code:
- one NDR row per (tenant, ndr_id); later attempts on the same AWB get new rows
- one conversation per NDR
- one write action per (tenant, NDR, proposal version, kind)
- at most one live (not failed/cancelled) action per (NDR, kind)
- every action has a unique, persistent idempotency key
- one brand setting per (tenant, brand)
- one notification per (subscription, message, kind)
- one open call per conversation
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
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import DeclarativeBase, Mapped, aliased, mapped_column

JsonType = JSON().with_variant(JSONB(), "postgresql")

LIVE_ACTION_STATUSES = ("pending", "in_flight", "uncertain", "acknowledged", "verified")
LAPSED = "lapsed"  # a confirmed booking whose time passed without a delivery, given up for a new one
CONFIRMED = ("acknowledged", "verified", LAPSED)  # the TMS took it, whatever became of it


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tms_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    request_times: Mapped[list[float]] = mapped_column(JsonType,nullable=False,server_default="[]")
    key_fingerprint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    tms_key_enc: Mapped[str] = mapped_column(Text, nullable=False)
    key_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Set for a visitor's practice desk: a fingerprint of the browser that opened it.
    practice_tag: Mapped[str | None] = mapped_column(String(64), unique=True)
    # How far its failed deliveries have been read from the TMS (ops/feed.py).
    feed: Mapped[dict[str, Any] | None] = mapped_column(JsonType)


class TestTms(Base):
    """The test shipments of one demo account (simulators/faketms/stored.py)."""

    __tablename__ = "test_tms"
    __test__ = False  # not a test, whatever pytest makes of the name

    account: Mapped[str] = mapped_column(String(40), primary_key=True)  # tenants.id
    state: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Heartbeat(Base):
    """When background work last finished a pass (ops/background.py)."""

    __tablename__ = "heartbeats"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Ndr(Base):
    __tablename__ = "ndrs"
    __table_args__ = (
        Index("ix_contact", "tenant_id", "contact_tag"),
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
    item: Mapped[str | None] = mapped_column(String(160))
    items: Mapped[list[dict[str, Any]] | None] = mapped_column(JsonType)  # sku, name, qty, image of each
    courier_enc: Mapped[str | None] = mapped_column(Text)  # the delivery person named on the desk
    preferred_language: Mapped[str | None] = mapped_column(String(20))
    contact_tag: Mapped[str | None] = mapped_column(String(64))
    pii_enc: Mapped[str | None] = mapped_column(Text)
    tms_status: Mapped[str | None] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="poll")
    # When the TMS was last asked what became of the booked re-attempt (ops/outcomes.py).
    looked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def latest_attempt():
    # The shipment endpoint is AWB-wide. Never credit the most recent
    # result to an old booking, including when a new NDR arrived during I/O.
    other = aliased(Ndr)
    return (
        select(other.id)
        .where(other.tenant_id == Ndr.tenant_id, other.awb == Ndr.awb)
        .order_by(other.attempt_no.desc().nulls_last(), other.first_seen_at.desc(), other.id.desc())
        .limit(1)
        .correlate(Ndr)
        .scalar_subquery()
    )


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
    # chat | voice | eval: the same engine serves every channel
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="chat", server_default="chat")
    # Which resolution the conversation is collecting: reattempt | address | payment | refusal
    workflow: Mapped[str | None] = mapped_column(String(30))
    # When the single silence reminder (then escalation) is due; NULL when nothing is scheduled
    followup_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    @hybrid_property
    def waiting_for_slot(self) -> bool:
        """The TMS accepted the change, but the customer still has to choose a time."""
        return self.state == "resolved" and self.workflow in ("address", "prepaid") and bool((self.draft or {}).get("time_next"))

    @waiting_for_slot.inplace.expression
    @classmethod
    def _waiting_for_slot_sql(cls):
        return (cls.state == "resolved") & cls.workflow.in_(("address", "prepaid")) & cls.draft["time_next"].as_boolean().is_(True)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        # A customer message resent after a lost reply carries the same ref.
        Index(
            "uq_messages_client_ref",
            "conversation_id",
            "client_ref",
            unique=True,
            postgresql_where=text("client_ref IS NOT NULL"),
        ),
        Index("ix_messages_thread", "conversation_id", "id"),
    )
    action_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("actions.id"))

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(20), nullable=False)  # customer | bot | agent | system
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str | None] = mapped_column(String(20))
    template: Mapped[str | None] = mapped_column(String(60))  # policy template used for bot messages
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="chat", server_default="chat")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    client_ref: Mapped[str | None] = mapped_column(String(64))
    # How the message is said aloud, for messages sent during a call. No personal data.
    spoken: Mapped[str | None] = mapped_column(Text)
    # The same in English, for the desk (ops/interpreter.py). Null: not looked at yet, or
    # already English. Empty: it stays untranslated.
    english: Mapped[str | None] = mapped_column(Text)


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
        Index("ix_actions_conversation", "conversation_id"),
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
    __table_args__ = (
        Index("ix_events_ndr_time", "ndr_pk", "id"),
        Index("ix_events_tenant", "tenant_id", "id"),
        Index("ix_events_kind", "kind", "conversation_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    ndr_pk: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ndrs.id"))
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"))
    action_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("actions.id"))
    kind: Mapped[str] = mapped_column(String(60), nullable=False)
    actor: Mapped[str] = mapped_column(String(20), nullable=False)
    detail: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BrandSetting(Base):
    """Per-brand behaviour the desk can configure. tenant_id NULL is the
    platform default used when a brand has no row of its own."""

    __tablename__ = "brand_settings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "brand", name="uq_brand_settings_tenant_brand"),
        Index(
            "uq_brand_settings_default_brand",
            "brand",
            unique=True,
            postgresql_where=text("tenant_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"))
    brand: Mapped[str] = mapped_column(String(120), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    tone: Mapped[str] = mapped_column(String(20), nullable=False, default="friendly")  # friendly | concise
    languages: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    actions_enabled: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    reminder_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    quiet_start_hour: Mapped[int] = mapped_column(Integer, nullable=False, default=21)
    quiet_end_hour: Mapped[int] = mapped_column(Integer, nullable=False, default=9)
    # Remind by a call inside the company's app instead of a chat message.
    voice_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    photos: Mapped[str | None] = mapped_column(String(300))  # address of product pictures, with {sku} in it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UsageRecord(Base):
    """Metered usage of paid services, for cost per rescued shipment.
    Units and INR cost are recorded at call time with the price assumption used."""

    __tablename__ = "usage_records"
    __table_args__ = (Index("ix_usage_tenant_time", "tenant_id", "created_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str | None] = mapped_column(ForeignKey("tenants.id"))
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"), index=True)
    provider: Mapped[str] = mapped_column(String(40), nullable=False)  # sarvam | tms | telephony | offline-rules
    operation: Mapped[str] = mapped_column(String(40), nullable=False)  # chat | translate | lid | stt | tts | call
    units: Mapped[float] = mapped_column(nullable=False, default=0)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)  # tokens | chars | seconds | requests
    cost_inr: Mapped[float] = mapped_column(nullable=False, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Presence(Base):
    """Who has a chat open and how far they have read. Not an audit record."""

    __tablename__ = "presence"
    __table_args__ = (Index("ix_presence_changed", "changed_at"),)

    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), primary_key=True)
    customer_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    customer_typing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    customer_seen: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    desk_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    desk_typing_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    desk_seen: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    # Database time of the last change another page should show at once.
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Call(Base):
    """One voice call inside the company's app. No audio is kept: what was said
    is in the conversation, as text."""

    __tablename__ = "calls"
    __table_args__ = (
        Index(
            "uq_calls_open",
            "conversation_id",
            unique=True,
            postgresql_where=text("status IN ('ringing','live')"),
        ),
        Index("ix_calls_conversation", "conversation_id", "rang_at"),
        Index("ix_calls_voiced", "rang_at", postgresql_where=text("voiced")),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), nullable=False)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), nullable=False)
    by: Mapped[str] = mapped_column(String(10), nullable=False)  # customer | asked | relay | desk | person
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # ringing | live | ended | missed | declined | cancelled
    reason: Mapped[str | None] = mapped_column(String(20))  # why it ended
    voiced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # by the speech service, not the browser
    rang_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # a page showed it
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    alive_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    said_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)  # last message said aloud
    turns: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    silent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # times nothing was heard in a row
    closing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # "anything else?" was asked
    # A person's own call: who calls, and how the two devices reach each other. The
    # line holds their internet addresses, so it is encrypted and gone when the call ends.
    agent: Mapped[str | None] = mapped_column(String(80))
    line: Mapped[str | None] = mapped_column(Text)


class Subscription(Base):
    """A place someone asked to be notified: an email address or one browser.

    scope: "chat:<conversation>" for a customer, "desk" for the operators,
    "desk:<tenant>" for the operator of one practice desk."""

    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("scope", "channel", "target_tag", name="uq_subscriptions_target"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    scope: Mapped[str] = mapped_column(String(60), nullable=False)
    channel: Mapped[str] = mapped_column(String(10), nullable=False)  # email | push
    target_enc: Mapped[str] = mapped_column(Text, nullable=False)
    target_tag: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # pending | active | stopped
    code_tag: Mapped[str | None] = mapped_column(String(64))
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    code_tries: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Notice(Base):
    """Outbox row for one notification. Holds no text: it is read at send time."""

    __tablename__ = "notices"
    __table_args__ = (
        Index(
            "uq_notices_message",
            "subscription_id",
            "message_id",
            "kind",
            unique=True,
            postgresql_where=text("message_id IS NOT NULL"),
        ),
        Index("ix_notices_due", "next_attempt_at", postgresql_where=text("status IN ('waiting','sending')")),
        Index("ix_notices_subscription", "subscription_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    subscription_id: Mapped[str] = mapped_column(ForeignKey("subscriptions.id"), nullable=False)
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"))
    message_id: Mapped[int | None] = mapped_column(ForeignKey("messages.id"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # message | call | escalated | wrote | code | hello
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # waiting | sending | sent | seen | dropped | failed
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
