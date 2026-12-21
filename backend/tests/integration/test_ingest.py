"""NDR feed polling: pagination to next_page null, dedupe, later attempts."""

from __future__ import annotations

from sqlalchemy import func, select

from relay.core.crypto import Vault
from relay.core.tenants import get_or_create_tenant
from relay.db.models import Ndr
from relay.ingestion.poller import poll_open_ndrs
from relay.integrations.tms.client import TmsClient
from tests.support.factories import seed_ndr


def test_poll_pages_dedupes_and_keeps_later_attempts(sf, settings, clock, fake, transport, tenant_key):
    ndrs = [seed_ndr(fake, tenant_key) for _ in range(120)]
    vault = Vault(settings.secret_key)
    with sf.begin() as session:
        tenant = get_or_create_tenant(session, vault, clock, tenant_key, 24)
        session.expunge(tenant)
    with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
        first = poll_open_ndrs(sf, vault, clock, tenant, tms)
        again = poll_open_ndrs(sf, vault, clock, tenant, tms)
        seed_ndr(fake, tenant_key, awb=ndrs[0]["awb"], attempt_no=2)  # second failed attempt, same AWB
        third = poll_open_ndrs(sf, vault, clock, tenant, tms)

    assert (first.pages, first.created, first.duplicates) == (3, 120, 0)
    assert (again.created, again.duplicates) == (0, 120)
    assert third.created == 1
    with sf() as session:
        assert session.scalar(select(func.count()).select_from(Ndr)) == 121
        assert session.scalar(select(func.count()).select_from(Ndr).where(Ndr.awb == ndrs[0]["awb"])) == 2
        stored = session.scalars(select(Ndr)).first()
        assert "Test Customer" not in (stored.pii_enc or "")  # PII is encrypted at rest
        assert vault.decrypt_json(stored.pii_enc)["name"].startswith("Test Customer")
