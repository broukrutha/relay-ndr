"""NDR ingestion from the TMS.

The feed is polled page by page until next_page is null, because the
ndr.created webhook is known to drop events. Rows are deduplicated by
(tenant, ndr_id); a later failed attempt on the same AWB has a new ndr_id and
becomes a new row. Customer PII is encrypted before it is stored.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from relay.core import audit
from relay.core.clock import Clock
from relay.core.crypto import Vault
from relay.db.models import Ndr, Tenant
from relay.integrations.tms.client import TmsClient
from relay.integrations.tms.status import is_terminal

log = logging.getLogger("relay.ingestion.poller")


@dataclass
class PollStats:
    pages: int = 0
    seen: int = 0
    created: int = 0
    duplicates: int = 0


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def item_name(items: Any) -> str | None:
    """What is in the parcel, in a few words: "Kurta", "Kurta × 2", "Kurta + 2 more"."""
    named = [i for i in items or [] if isinstance(i, dict) and str(i.get("name") or "").strip()] if isinstance(items, list) else []
    if not named:
        return None
    text = " ".join(str(named[0]["name"]).split())[:120]
    if len(named) > 1:
        return f"{text} + {len(named) - 1} more"
    qty = named[0].get("qty")
    return f"{text} × {qty}" if isinstance(qty, int) and qty > 1 else text


def listed(items: Any) -> list[dict[str, Any]] | None:
    """The named items of the parcel, with only what Relay shows."""
    out = []
    for item in items if isinstance(items, list) else []:
        name = " ".join(str(item.get("name") or "").split()) if isinstance(item, dict) else ""
        if name:
            qty, sku = item.get("qty"), str(item.get("sku") or "").strip()
            out.append({"name": name[:120], "qty": qty if isinstance(qty, int) and qty > 0 else 1, "sku": sku[:80] or None})
    return out[:20] or None


def _values(vault: Vault, now: datetime, tenant_id: str, item: dict[str, Any], source: str) -> dict[str, Any]:
    customer = item.get("customer") or {}
    pii = {
        "name": customer.get("name"),
        "phone": customer.get("phone"),
        "address": item.get("address"),
    }
    digits = "".join(c for c in str(pii["phone"] or "") if c.isdigit())
    identity = "phone:"+digits[-10:] if len(digits)>=10 else "awb:"+str(item["awb"])
    return dict(
        contact_tag=vault.fingerprint(tenant_id+":"+identity),
        tenant_id=tenant_id,
        ndr_id=str(item["ndr_id"]),
        awb=str(item["awb"]),
        brand=item.get("brand"),
        reason_code=str(item.get("reason_code") or "UNKNOWN"),
        courier_remark=item.get("courier_remark"),
        attempt_no=item.get("attempt_no"),
        attempted_at=_parse_dt(item.get("attempted_at")),
        payment_mode=item.get("payment_mode"),
        cod_amount=item.get("cod_amount"),
        item=item_name(item.get("items")),
        items=listed(item.get("items")),
        preferred_language=customer.get("preferred_language"),
        pii_enc=vault.encrypt_json(pii),
        tms_status=item.get("status"),
        source=source,
        first_seen_at=now,
        updated_at=now,
    )


def insert_page(session: Session, vault: Vault, clock: Clock, tenant_id: str, items: list[dict[str, Any]], source: str) -> int:
    """Store the NDRs of one page that are new, in one statement. The number of new ones."""
    rows = [
        {"id": uuid.uuid4(), **_values(vault, clock.now(), tenant_id, item, source)}
        for item in items
        if item.get("ndr_id") and item.get("awb")
    ]
    if not rows:
        return 0
    query = insert(Ndr).values(rows).on_conflict_do_nothing(constraint="uq_ndrs_tenant_ndr")
    return len(session.execute(query.returning(Ndr.id)).all())


def upsert_ndr(session: Session, vault: Vault, clock: Clock, tenant_id: str, item: dict[str, Any], source: str) -> tuple[Ndr, bool]:
    now = clock.now()
    values = _values(vault, now, tenant_id, item, source)
    inserted = session.execute(
        insert(Ndr).values(**values).on_conflict_do_nothing(constraint="uq_ndrs_tenant_ndr").returning(Ndr.id)
    ).scalar_one_or_none()
    ndr = session.scalars(select(Ndr).where(Ndr.tenant_id == tenant_id, Ndr.ndr_id == values["ndr_id"]).with_for_update()).one()
    if inserted is None:
        if not ndr.contact_tag:
            ndr.contact_tag = values["contact_tag"]
        # The feed describes an NDR, not the current shipment. Replaying an
        # open NDR must not undo a terminal result checked against the TMS.
        if item.get("status") and not is_terminal(ndr.tms_status) and ndr.tms_status != item["status"]:
            ndr.tms_status = item.get("status")
            ndr.updated_at = now
        ndr.item = ndr.item or values["item"]
        ndr.items = ndr.items or values["items"]
        return ndr, False
    audit.record(session, clock, tenant_id=tenant_id, ndr_pk=ndr.id, kind="ndr.ingested", source=source,
                 reason_code=ndr.reason_code, attempt_no=ndr.attempt_no)
    return ndr, True


def poll_open_ndrs(sf: sessionmaker, vault: Vault, clock: Clock, tenant: Tenant, client: TmsClient,
                   per_page: int = 50, max_pages: int = 500) -> PollStats:
    stats = PollStats()
    page: int | None = 1
    while page is not None and stats.pages < max_pages:
        result = client.list_ndrs(status="open", page=page, per_page=per_page)
        stats.pages += 1
        with sf.begin() as session:
            for item in result.items:
                stats.seen += 1
                _ndr, created = upsert_ndr(session, vault, clock, tenant.id, item, source="poll")
                if created:
                    stats.created += 1
                else:
                    stats.duplicates += 1
        page = result.next_page
    log.info("poll tenant=%s pages=%s seen=%s created=%s", tenant.id, stats.pages, stats.seen, stats.created)
    return stats
