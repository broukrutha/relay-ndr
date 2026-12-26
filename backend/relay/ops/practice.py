"""Practice desks: the real product on test shipments.

Each browser that opens the practice desk gets its own tenant of the TMS
sandbox. Its shipments are created there, its bookings are written there, and
everything runs through the same engine as real cases. The browser's random
key is the only credential; Relay stores its fingerprint, never the key.

When the sandbox does not take a new shipment, it is made in Relay's own test TMS
(simulators/faketms/stored.py), and the desk says so.

The sandbox also gives each tenant 2,000 failed deliveries. The desk reads them
when it is asked to (ops/feed.py). Somebody with a sandbox key of their own can
open that account instead, with the chats the evaluator started in it.
"""

from __future__ import annotations

import hmac
import logging
from datetime import datetime, timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from relay.bootstrap import reserve
from relay.conversation.engine import Engine
from relay.core.tenants import get_or_create_tenant, tenant_api_key
from relay.db.models import Conversation, Ndr, Tenant
from relay.integrations.tms.client import TmsClient
from relay.integrations.tms.sandbox import ATTEMPTS, Sandbox, SandboxError, SandboxKeyRefused
from relay.simulators.faketms.stored import StoredTms, is_ours, new_key

log = logging.getLogger("relay.practice")

DAY = timedelta(hours=24)
EXAMPLE_COURIER = {"name": "Ravi Kumar", "phone": None, "example": True}
SHIPMENTS_PER_DESK = 40  # per 24 hours
CHATS_PER_DESK = 200  # started from the feed, per 24 hours
ACCOUNT_S = 12 * 3600  # a desk opened with a TMS key stays open this long
OUT = timedelta(minutes=2)  # after the sandbox refused, one try is enough: a visitor waits for each
NEW_DESKS = ((timedelta(hours=1), 250), (DAY, 1500))  # in all. A busy hour does not close the demo for the day


class LimitReached(Exception):
    """The text is for the visitor."""


def find(engine: Engine, tag: str) -> str | None:
    """The tenant behind this browser, if it has created a shipment before."""
    with engine.sf() as session:
        return session.scalar(select(Tenant.id).where(Tenant.practice_tag == tag))


def connect(engine: Engine, key: str, *, transport: httpx.BaseTransport | None = None) -> str:
    """The tenant of a TMS sandbox key, once the TMS has accepted the key."""
    with TmsClient(engine.settings.tms_base_url, key, transport=transport, timeout=engine.settings.tms_timeout_s) as client:
        client.list_ndrs(per_page=1)
    with engine.sf.begin() as session:
        return get_or_create_tenant(session, engine.vault, engine.clock, key, engine.settings.tenant_key_ttl_hours).id


def pass_for(engine: Engine, tenant_id: str) -> str:
    """What the browser keeps instead of the TMS key."""
    until = int(engine.clock.now().timestamp()) + ACCOUNT_S
    return f"acct_{tenant_id}.{until}.{_seal(engine, tenant_id, until)}"


def _seal(engine: Engine, tenant_id: str, until: int) -> str:
    return engine.vault.fingerprint(f"tms-account:{tenant_id}:{until}")


def holder(engine: Engine, account: str) -> str | None:
    """The tenant a pass opens, or None."""
    tenant_id, until, seal = account.removeprefix("acct_").split(".")
    if not hmac.compare_digest(seal, _seal(engine, tenant_id, int(until))) or int(until) < engine.clock.now().timestamp():
        return None
    return tenant_id


def _open(engine: Engine, tag: str, sandbox: Sandbox, now: datetime) -> tuple[str, str]:
    """(tenant id, key) of this browser's tenant, created on first use. One that was made while
    the sandbox was out moves there as soon as the sandbox makes an account; its cases stay."""
    held = None
    with engine.sf.begin() as session:
        tenant = session.scalars(select(Tenant).where(Tenant.practice_tag == tag).with_for_update()).first()
        if tenant is not None:
            # The visitor holds the browser key, so using the desk keeps it alive.
            tenant.key_expires_at = now + timedelta(hours=engine.settings.tenant_key_ttl_hours)
            held = tenant.id, engine.vault.decrypt(tenant.tms_key_enc)
            if not is_ours(held[1]):
                return held
        for span, limit in NEW_DESKS if held is None else ():
            recent = select(func.count()).where(Tenant.practice_tag.is_not(None), Tenant.created_at > now - span)
            if session.scalar(recent) >= limit:
                when = "tomorrow" if span == DAY else "in an hour"
                raise LimitReached(f"Many people are trying the demo at the moment. Please come back {when}.")
    try:
        key = sandbox.tenant("Relay practice")
    except SandboxError as why:
        _is_out(engine, now, why)
        if held:
            return held
        key = new_key()
    try:
        with engine.sf.begin() as session:
            if held:
                tenant = session.get(Tenant, held[0], with_for_update=True)
                now_held = engine.vault.decrypt(tenant.tms_key_enc)
                if not is_ours(now_held):  # another window was faster
                    return tenant.id, now_held
                tenant.key_fingerprint, tenant.tms_key_enc = engine.vault.fingerprint(key), engine.vault.encrypt(key)
                return tenant.id, key
            tenant = get_or_create_tenant(session, engine.vault, engine.clock, key, engine.settings.tenant_key_ttl_hours)
            tenant.practice_tag = tag
            session.flush()
            return tenant.id, key
    except IntegrityError:  # two first clicks at once: both use the tenant that won
        return _open(engine, tag, sandbox, now)


def _is_out(engine: Engine, now: datetime, why: SandboxError) -> None:
    log.warning("the sandbox made nothing (%s): the test TMS stands in", why)
    engine.sandbox_out_until = now + OUT


def _held(engine: Engine, tenant_id: str) -> tuple[str, str]:
    with engine.sf() as session:
        return tenant_id, tenant_api_key(engine.vault, engine.clock, session.get(Tenant, tenant_id))


def create(
    engine: Engine, tag: str, reason: str, language: str, *, account: str | None = None, lose_reply: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Create a shipment in the TMS sandbox and open its conversation. `account`
    is the tenant of somebody who gave their own key: that one has no stand-in.
    Only the stand-in can lose a reply on purpose."""
    now = engine.clock.now()
    address = engine.settings.tms_base_url if account else engine.settings.practice_tms_url
    out = engine.sandbox_out_until and now < engine.sandbox_out_until
    with Sandbox(address, transport=transport, attempts=1 if out else ATTEMPTS) as sandbox:
        tenant_id, key = _held(engine, account) if account else _open(engine, tag, sandbox, now)
        with engine.sf() as session:
            made = session.scalar(
                select(func.count())
                .select_from(Conversation)
                .join(Ndr, Conversation.ndr_pk == Ndr.id)
                .where(Conversation.tenant_id == tenant_id, Conversation.created_at > now - DAY, Ndr.source.in_(("sandbox", "test")))
            )
        if made >= SHIPMENTS_PER_DESK:
            raise LimitReached("This practice desk has had its shipments for today. Please come back tomorrow.")
        reserve(engine.sf, engine.clock, tenant_id, False)  # part of this tenant's 30 requests a minute
        source = "sandbox"
        try:
            if lose_reply and not account:
                source, item = "test", StoredTms(engine.sf, engine.clock, tenant_id, engine.vault).shipment(key, reason, language, True)
            elif is_ours(key):
                raise SandboxError("no account")
            else:
                item = sandbox.shipment(key, reason, language)
        except SandboxKeyRefused:
            if account:
                raise
            # The sandbox was reset. Keep the old cases readable under another tag.
            with engine.sf.begin() as session:
                session.get(Tenant, tenant_id).practice_tag = "retired:" + tenant_id[:48]
            tenant_id, key = _open(engine, tag, sandbox, now)
            item = sandbox.shipment(key, reason, language)
        except SandboxError as why:
            if account:
                raise
            _is_out(engine, now, why)
            source, item = "test", StoredTms(engine.sf, engine.clock, tenant_id, engine.vault).shipment(key, reason, language)
    cid = engine.open_case(tenant_id, item, channel="demo", source=source, language=language)[0]
    with engine.sf.begin() as session:  # the sandbox names nobody, so practice shows an example, labelled as one
        ndr = session.get(Ndr, session.get(Conversation, cid).ndr_pk)
        ndr.courier_enc = ndr.courier_enc or engine.vault.encrypt_json(EXAMPLE_COURIER)
    return cid
