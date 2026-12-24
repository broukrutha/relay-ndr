"""Tenants are identified by an HMAC fingerprint of their TMS API key.

The key itself is stored encrypted with an expiry and is used only for that
tenant's TMS calls; there is no global fallback key.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relay.core.clock import Clock
from relay.core.crypto import Vault
from relay.db.models import Action, Tenant

NO_CLIENT = "no TMS client"  # why a write could not be sent at all


class TenantKeyExpired(Exception):
    pass


def get_or_create_tenant(session: Session, vault: Vault, clock: Clock, api_key: str, ttl_hours: int) -> Tenant:
    now = clock.now()
    fingerprint = vault.fingerprint(api_key)
    tenant_id = "ten_" + fingerprint[:32]
    stmt = (
        insert(Tenant)
        .values(
            id=tenant_id,
            key_fingerprint=fingerprint,
            tms_key_enc=vault.encrypt(api_key),
            key_expires_at=now + timedelta(hours=ttl_hours),
            created_at=now,
        )
        .on_conflict_do_update(
            index_elements=[Tenant.key_fingerprint],
            set_={"tms_key_enc": vault.encrypt(api_key), "key_expires_at": now + timedelta(hours=ttl_hours)},
        )
    )
    session.execute(stmt)
    # A STOP that could not be written because the key had run out is sent now, also
    # when the desk has closed the case. A booking is not: a person has decided on it.
    session.execute(
        update(Action)
        .where(Action.tenant_id == tenant_id, Action.kind == "opt_out", Action.escalated, Action.status.in_(("pending", "in_flight", "uncertain")),
               Action.last_error.like(NO_CLIENT + "%"))
        .values(escalated=False, settled_at=None, next_attempt_at=now)
    )
    return session.scalars(select(Tenant).where(Tenant.id == tenant_id)).one()


def tenant_api_key(vault: Vault, clock: Clock, tenant: Tenant) -> str:
    """The key of a demo account was made by Relay in the sandbox and stays usable.
    A key that somebody lent is used for a limited time only."""
    if tenant.practice_tag is None and tenant.key_expires_at <= clock.now():
        raise TenantKeyExpired(tenant.id)
    return vault.decrypt(tenant.tms_key_enc)
