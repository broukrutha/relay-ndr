"""Tenants are identified by an HMAC fingerprint of their TMS API key.

The key itself is stored encrypted with an expiry and is used only for that
tenant's TMS calls; there is no global fallback key.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from relay.core.clock import Clock
from relay.core.crypto import Vault
from relay.db.models import Tenant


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
    return session.scalars(select(Tenant).where(Tenant.id == tenant_id)).one()


def tenant_api_key(vault: Vault, clock: Clock, tenant: Tenant) -> str:
    if tenant.key_expires_at <= clock.now():
        raise TenantKeyExpired(tenant.id)
    return vault.decrypt(tenant.tms_key_enc)
