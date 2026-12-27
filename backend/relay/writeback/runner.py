"""Durable execution of TMS writes (transactional outbox).

The rules, in plain words:
1. The confirmed payload and a fresh idempotency key are saved in the same
   database transaction that records the customer's confirmation. Nothing is
   sent before that commit.
2. A worker claims an action with SELECT ... FOR UPDATE SKIP LOCKED and a
   time-limited lease, marks it in_flight, and commits BEFORE the network
   call. No database transaction is held open during network I/O.
3. Every retry sends the exact saved payload with the same key. A new key
   is only ever created for a new confirmed proposal (a new action row).
4. If the outcome is unknown (timeout, dropped connection, 5xx, or a worker
   that died mid-send and let its lease expire), the action becomes
   `uncertain`. Before sending again we reconcile against the shipment
   timeline. Each write's note carries a per-action reference (RL-...), and
   the TMS echoes the note into the timeline, so the entry that proves OUR
   write is unambiguous. A note-free entry may corroborate a matching 2xx
   response but cannot prove ownership after a lost response. An address, a
   payment link and an opt-out take no note: for them the shipment has to hold
   what the customer asked for, recorded right after we sent it.
5. Success is claimed only on a 2xx from the TMS (`acknowledged`) or a
   matching timeline entry (`verified`).
6. After max attempts the action is escalated to the desk with its evidence.
   The same happens when the timeline cannot be read, or never shows an
   acknowledged write, after MAX_READ_CHECKS reads with growing backoff.
7. The TMS books again whenever it is asked to, also beside a booking that
   another channel made. So a re-attempt is sent only when the TMS holds none:
   the same day and slot counts as done, another one goes to the desk.
"""

from __future__ import annotations

import logging
import random
import re
import socket
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from relay.conversation.policy import SLOTS, check_booking, has_passed
from relay.core import audit
from relay.core.clock import Clock, ist_now
from relay.core.tenants import NO_CLIENT
from relay.db.models import Action, Conversation, Ndr, Tenant, latest_attempt
from relay.integrations.tms.client import (
    TmsAmbiguous,
    TmsClient,
    TmsError,
    TmsNotSent,
    TmsRateLimited,
    TmsRejected,
    shipment_timeline,
)
from relay.integrations.tms.status import END_STATES, RETURN_STATES, is_terminal, normalise, write_blocker

log = logging.getLogger("relay.writeback")

CLAIMABLE = ("pending", "in_flight", "uncertain", "acknowledged")
SETTLED = ("acknowledged", "verified", "failed", "cancelled")
MOVED = "shipment.moved_to_test_tms"  # a demo shipment that the sandbox no longer takes changes for
REFUSED_FOR_GOOD = 3  # sends with the same key. The sandbox also fails now and then while it works
BACKOFF_BASE_S = 1.0
BACKOFF_CAP_S = 60.0
# Timeline reads (verification and reconciliation) back off on their own count
# so a write that never shows up cannot poll the tenant's rate budget forever.
READ_BACKOFF_BASE_S = 5.0
READ_BACKOFF_CAP_S = 600.0
MAX_READ_CHECKS = 8
ANSWER_LOST_WITHIN = timedelta(minutes=1)  # a write that arrived is on the timeline by then
SAFE_STATUSES = END_STATES | RETURN_STATES | {"NDR", "REATTEMPT_SCHEDULED"}
# Consequential writes re-read the shipment before their first send: the live
# TMS accepts a re-attempt even after RTO_CONFIRMED, so only this check stops a
# late "yes" from undoing a return. Opt-out is never blocked.
CHECKED_KINDS = ("reattempt", "address", "prepaid", "rto")
STALE_PREFIX = "shipment changed: "


RATE_LIMITED = "rate limited"  # how last_error ends when the TMS said to wait
BOOKED_ELSEWHERE = "booked_elsewhere"
WITHDRAWN = "withdrawn"  # in the evidence: the customer took it back before the TMS answered


@dataclass
class Outcome:
    status: str
    next_in_s: float | None = None
    error: str | None = None
    http_status: int | None = None
    evidence: dict[str, Any] | None = None
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    escalate: str | None = None  # hand to the desk now, with this reason


def _checks(action: Action, name: str) -> int:
    try:
        return int((action.evidence or {}).get(name, 0))
    except (TypeError, ValueError):
        return 0


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


_DETAIL = re.compile(r"^\s*(\d{4}-\d{2}-\d{2})\s+(morning|afternoon|evening)\b(?::\s*(.*))?$", re.S)
_REF = re.compile(r"\bRef (RL-[0-9a-f]{12})\b")


def reference_of(payload: dict[str, Any]) -> str | None:
    match = _REF.search(str(payload.get("note") or ""))
    return match.group(1) if match else None


def _entry_fields(entry: dict[str, Any]) -> tuple[str | None, str | None, str]:
    """Date, slot and note of a timeline entry. The live sandbox encodes
    re-attempts as detail="YYYY-MM-DD slot: note"; structured fields are also accepted."""
    detail = str(entry.get("detail") or "")
    date_v, slot_v, note = entry.get("date"), entry.get("slot"), str(entry.get("note") or "")
    m = _DETAIL.match(detail)
    if m:
        date_v, slot_v, note = date_v or m.group(1), slot_v or m.group(2), note or (m.group(3) or "")
    return date_v, slot_v, note.strip()


def _entry_time(entry: dict[str, Any]) -> datetime | None:
    raw = entry.get("at") or entry.get("timestamp") or entry.get("created_at")
    if not raw:
        return None
    try:
        at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else None


def find_timeline_match(shipment: dict[str, Any], payload: dict[str, Any], sent_after: datetime | None) -> dict | None:
    """Evidence that OUR write was applied.

    1. Strong: a re-attempt entry for the same date and slot whose note carries
       this action's reference.
    2. Fallback for TMS variants that drop notes: same date and slot, no note
       at all, recorded after our first send. An entry with someone else's
       note, or an older identical slot, is never evidence.
    """
    ref = reference_of(payload)
    candidate = None
    for entry in shipment_timeline(shipment):
        if "REATTEMPT" not in str(entry.get("event", entry.get("type", ""))).upper():
            continue
        date_v, slot_v, note = _entry_fields(entry)
        if date_v != payload.get("date") or slot_v != payload.get("slot"):
            continue
        summary = {"event": "REATTEMPT_SCHEDULED", "date": date_v, "slot": slot_v, "at": _iso(_entry_time(entry))}
        if ref and reference_of({"note": note}) == ref:
            return {**summary, "matched_by": "reference", "reference": ref}
        if note:
            continue  # another writer's re-attempt
        at = _entry_time(entry)
        if at and sent_after and at >= sent_after:
            candidate = {**summary, "matched_by": "date_slot_after_send"}
    return candidate


_RECORDED_AS = {"address": "ADDRESS_UPDATED", "prepaid": "PAYMENT_LINK_SENT"}
ADDRESS = ("line1", "landmark", "city", "pincode")


def _plain(value: object) -> str:
    return " ".join(str(value or "").split()).casefold()


def find_recorded(shipment: dict[str, Any], snap: dict[str, Any]) -> dict[str, Any] | None:
    """A sent address, payment link or opt-out whose answer was lost: the shipment holds what
    the customer asked for, and shows the change right after we sent it. What stood there
    before, or was written much later, proves nothing. Never contains the address itself."""
    if snap["kind"] == "opt_out":
        return {"event": "CUSTOMER_OPTED_OUT"} if shipment.get("opted_out") is True else None
    event, sent, last = _RECORDED_AS.get(snap["kind"]), snap["first_sent_at"], snap["last_attempt_at"]
    if not (event and sent and last):
        return None
    if event == "PAYMENT_LINK_SENT":
        holds = normalise(shipment.get("payment_mode")) in ("PREPAID", "PREPAID_PENDING")
    else:
        now, asked = shipment.get("address"), snap["payload"]
        holds = isinstance(now, dict) and all(_plain(now.get(part)) == _plain(asked.get(part)) for part in ADDRESS)
    for entry in reversed(shipment_timeline(shipment)) if holds else []:
        at = _entry_time(entry)
        if normalise(entry.get("event")) == event and at and sent <= at <= last + ANSWER_LOST_WITHIN:
            return {"event": event, "at": _iso(at)}
    return None


def _same_slot(value: object, payload: dict) -> bool:
    return isinstance(value, dict) and all(value.get(k) == payload.get(k) for k in ("date", "slot"))


def _receipt(data: dict, payload: dict) -> dict:
    """Construct evidence from known fields. Never copy a nested TMS object."""
    receipt: dict[str, Any] = {}
    status = normalise(data.get("status"))
    if status in SAFE_STATUSES:
        receipt["status"] = status
    if isinstance(data.get("opted_out"), bool):
        receipt["opted_out"] = data["opted_out"]
    mode = normalise(data.get("payment_mode"))
    if mode in {"COD", "PREPAID", "PREPAID_PENDING"}:
        receipt["payment_mode"] = mode
    if payload.get("date") and _same_slot(data.get("next_attempt"), payload):
        receipt["next_attempt"] = {"date": payload["date"], "slot": payload["slot"]}
    return receipt


def later_bookings(shipment: dict[str, Any], payload: dict[str, Any], sent_at: datetime | None) -> list[datetime | None]:
    """When re-attempts that are not this write were recorded after it, oldest first."""
    ref, found = reference_of(payload), []
    for entry in shipment_timeline(shipment):
        if "REATTEMPT" not in str(entry.get("event", entry.get("type", ""))).upper():
            continue
        if ref and ref in _entry_fields(entry)[2]:
            found = []  # what stands before it is not later
            continue
        at = _entry_time(entry)
        if at is None or sent_at is None or at > sent_at:
            found.append(at)
    return found


def _slot(day: Any, slot: Any) -> dict[str, str]:
    """An empty result means the upstream booking cannot safely be shown or overwritten."""
    if not isinstance(day, str) or slot not in SLOTS:
        return {}
    try:
        return {"date": date.fromisoformat(day).isoformat(), "slot": slot}
    except ValueError:
        return {}


def rival_booking(shipment: dict[str, Any], payload: dict[str, Any], sent_at: datetime | None) -> dict[str, Any] | None:
    """Another channel's re-attempt that arrived between our last look and our write.
    The TMS has no way to book only if nobody else has, so this can be seen but not prevented."""
    ref = str(reference_of(payload))
    for entry in shipment_timeline(shipment):
        if "REATTEMPT" not in str(entry.get("event", entry.get("type", ""))).upper():
            continue
        day, slot, note = _entry_fields(entry)
        at = _entry_time(entry)
        if ref not in note and at and sent_at and at >= sent_at and (day, slot) != (payload["date"], payload["slot"]):
            return {**_slot(day, slot), "at": _iso(at)}
    return None


def standing_booking(shipment: dict[str, Any], now_ist: datetime) -> dict[str, str] | None:
    """None means no active booking. An unreadable active booking returns {} to block dispatch."""
    if "REATTEMPT" not in normalise(shipment.get("status")):
        return None
    held = shipment.get("next_attempt") or {}
    if not isinstance(held, dict):
        return {}
    day, slot = held.get("date"), held.get("slot")
    for entry in [] if day else reversed(shipment_timeline(shipment)):
        if "REATTEMPT" in str(entry.get("event", entry.get("type", ""))).upper():
            day, slot, _ = _entry_fields(entry)
            break
    booking = _slot(day, slot)
    if booking and has_passed(date.fromisoformat(booking["date"]), booking["slot"], now_ist):
        return None
    return booking


class ActionRunner:
    def __init__(
        self,
        session_factory: sessionmaker,
        clock: Clock,
        tms_for_tenant: Callable[[Tenant], TmsClient],
        *,
        lease_seconds: int = 30,
        max_attempts: int = 8,
        worker_id: str | None = None,
        on_settled: Callable[[Session, Action], None] | None = None,
        decrypt_payload: Callable[[str], dict] | None = None,
        rng: random.Random | None = None,
    ):
        self.sf = session_factory
        self.clock = clock
        self.tms_for_tenant = tms_for_tenant
        self.lease = timedelta(seconds=lease_seconds)
        self.max_attempts = max_attempts
        self.worker_id = worker_id or f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"
        self.on_settled = on_settled
        self.decrypt_payload = decrypt_payload
        self.rng = rng or random.Random()

    # -- public ------------------------------------------------------------
    def run_once(self, action_id: uuid.UUID | None = None) -> uuid.UUID | None:
        """Claim one due action (optionally a specific one) and advance it."""
        claim = self._claim(action_id)
        if claim is None:
            return None
        action_id, mode, snapshot, client = claim
        try:
            outcome = self._execute(mode, snapshot, client)
        finally:
            client.close()
        self._apply(action_id, mode, outcome)
        return action_id

    def run_due(self, limit: int = 20) -> int:
        done = 0
        while done < limit and self.run_once() is not None:
            done += 1
        return done

    def run_until_settled(self, action_id: uuid.UUID, deadline_s: float, limited_s: float = 0) -> Action:
        """Used on the synchronous path (chat/eval request): keep advancing the
        action until it settles or the deadline passes. When the TMS itself says
        how long to wait (429), the end is known and `limited_s` holds instead.
        Waits use the clock, so tests advance virtual time instead of sleeping."""
        start = self.clock.now()
        end, limited_end = (start + timedelta(seconds=s) for s in (deadline_s, max(deadline_s, limited_s)))
        while True:
            self.run_once(action_id)
            with self.sf() as session:
                action = session.get(Action, action_id)
                assert action is not None
                session.expunge(action)
            if action.status in SETTLED or action.escalated:
                if action.status != "acknowledged":
                    return action
                # acknowledged is enough to tell the customer; verification continues in the worker
                return action
            now = self.clock.now()
            wait_until = action.next_attempt_at or (now + timedelta(milliseconds=200))
            if action.lease_owner and action.lease_owner != self.worker_id and action.lease_expires_at:
                wait_until = min(action.lease_expires_at, now + timedelta(milliseconds=500))
            if wait_until > (limited_end if (action.last_error or "").endswith(RATE_LIMITED) else end):
                return action
            self.clock.sleep(max(0.0, (wait_until - now).total_seconds()))

    # -- claim -------------------------------------------------------------
    def _claim(self, action_id: uuid.UUID | None):
        now = self.clock.now()
        with self.sf.begin() as session:
            query = (
                select(Action)
                .where(
                    Action.status.in_(CLAIMABLE),
                    Action.escalated.is_(False),
                    or_(Action.next_attempt_at.is_(None), Action.next_attempt_at <= now),
                    or_(Action.lease_expires_at.is_(None), Action.lease_expires_at <= now),
                )
                .order_by(Action.next_attempt_at.nulls_first(), Action.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if action_id is not None:
                query = query.where(Action.id == action_id)
            action = session.scalars(query).first()
            if action is None:
                return None
            ctx = dict(tenant_id=action.tenant_id, ndr_pk=action.ndr_pk, conversation_id=action.conversation_id, action_id=action.id)
            conv = session.get(Conversation, action.conversation_id) if action.conversation_id else None
            stopped = bool(conv is not None and conv.opted_out) and action.kind != "opt_out"
            if not (stopped and action.status == "pending"):
                return self._lease(session, action, ctx, now, stopped)
            # The customer said STOP (here or, for the same contact, in another
            # conversation) before this write was ever sent: it is never sent.
            action.status = "cancelled"
            action.settled_at = now
            action.next_attempt_at = None
            action.updated_at = now
            audit.record(session, self.clock, kind="action.cancelled", reason="customer_stop", **ctx)
        # Committed; look for the next due action (the cancelled one is no longer claimable).
        return self._claim(None) if action_id is None else None

    def _lease(self, session: Session, action: Action, ctx: dict[str, Any], now: datetime, stopped: bool):
        """Take the lease on a locked, claimable action (same transaction as the claim)."""
        if action.status == "in_flight":
            # The previous holder's lease expired mid-send: it may have crashed
            # after the TMS applied the write. Treat the outcome as unknown.
            audit.record(session, self.clock, kind="action.lease_expired", previous_owner=action.lease_owner, **ctx)
            action.status = "uncertain"

        if action.status == "pending":
            mode = "send"
            action.status = "in_flight"
            # Only count a dispatch after the read-only checks have passed.
        elif action.status == "uncertain":
            mode = "reconcile"
            audit.record(session, self.clock, kind="action.reconcile_started", attempt=action.attempt_count, **ctx)
        else:  # acknowledged
            mode = "verify"

        action.lease_owner = self.worker_id
        action.lease_expires_at = now + self.lease
        action.updated_at = now
        tenant = session.get(Tenant, action.tenant_id)
        payload = dict(action.payload)
        if action.kind == "address":
            assert self.decrypt_payload is not None
            payload = self.decrypt_payload(payload["sealed"])
        snapshot = {
            "id": action.id,
            "conversation_id": action.conversation_id,
            "kind": action.kind,
            "awb": action.awb,
            "payload": payload,
            "key": str(action.idempotency_key),
            "first_sent_at": action.first_sent_at,
            "last_attempt_at": action.last_attempt_at,
            "attempt_count": action.attempt_count,
            "evidence": dict(action.evidence or {}),
            "stopped": stopped or bool((action.evidence or {}).get(WITHDRAWN)),
        }
        try:
            client = self.tms_for_tenant(tenant)
        except Exception as exc:  # e.g. the tenant's TMS key expired
            action.escalated = True
            action.last_error = f"{NO_CLIENT}: {type(exc).__name__}"
            action.lease_owner = None
            action.lease_expires_at = None
            audit.record(session, self.clock, kind="action.escalated", reason="no_tms_client", **ctx)
            if self.on_settled is not None:
                self.on_settled(session, action)
            return None
        return action.id, mode, snapshot, client

    # -- network (no DB transaction open) ----------------------------------
    def _execute(self, mode: str, snap: dict[str, Any], client: TmsClient) -> Outcome:
        if mode == "verify":
            return self._verify(snap, client)
        if mode == "reconcile" and snap.get("stopped"):
            return self._reconcile_after_stop(snap, client)
        if mode == "reconcile":
            if snap["kind"] == "opt_out":
                try:
                    found = find_recorded(client.get_shipment(snap["awb"]), snap)
                except TmsError:
                    found = None  # a STOP does not wait for a look: the same key is sent again
                if found:
                    return self._recorded(found)
            if snap["kind"] in ("address", "prepaid", "rto"):
                deferred = self._precheck(snap, client)
                if deferred is not None:
                    if deferred.status == "pending":
                        deferred.status = "uncertain"
                    return deferred
            if snap["kind"] == "reattempt":
                evidence = dict(snap.get("evidence") or {})
                checks = int(evidence.get("reconcile_checks", 0)) + 1
                evidence["reconcile_checks"] = checks
                try:
                    shipment = client.shipment_now(snap["awb"])
                except TmsRateLimited as exc:
                    return Outcome("uncertain", next_in_s=max(exc.retry_after, self._read_backoff(checks)),
                                   error="reconcile rate limited", http_status=429, evidence=evidence)
                except TmsError as exc:
                    return Outcome("uncertain", next_in_s=self._read_backoff(checks),
                                   error=f"reconcile failed: {exc}"[:200], evidence=evidence)
                if shipment.get("awb", snap["awb"]) != snap["awb"]:
                    return self._blocked("awb_mismatch")
                match = find_timeline_match(shipment, snap["payload"], snap["first_sent_at"])
                if match and match["matched_by"] == "reference":
                    proof = {"source": "timeline_reconcile", "entry": match}
                    return self._verified(snap, shipment, proof, match, "action.reconciled_found")
                blocker = write_blocker(shipment)
                if blocker:
                    return self._blocked(blocker, pre_events=[("action.reconciled_not_found", {})])
                held = standing_booking(shipment, ist_now(self.clock))
                if held == {}:
                    return self._blocked("unreadable_booking")
                if held:
                    # A slot may appear before the timeline catches up. Wait for the
                    # reference, without another POST or attributing this to Relay.
                    if _same_slot(held, snap["payload"]) and not any(
                        _entry_fields(e)[:2] == (held["date"], held["slot"])
                        and "REATTEMPT" in str(e.get("event", e.get("type", ""))).upper()
                        for e in shipment_timeline(shipment)
                    ):
                        return Outcome("uncertain", next_in_s=self._read_backoff(checks), evidence=evidence,
                                       error="awaiting booking reference", events=[("action.awaiting_reference", {})])
                    return self._held(held, snap["payload"], pre_events=[("action.reconciled_not_found", {})])
                return self._send(snap, client, previously_uncertain=True,
                                  pre_events=[("action.reconciled_not_found", {})])
            return self._send(snap, client, previously_uncertain=True)
        if snap["kind"] in CHECKED_KINDS:
            deferred = self._precheck(snap, client)
            if deferred is not None:
                return deferred
        return self._send(snap, client, previously_uncertain=False)

    def _reconcile_after_stop(self, snap: dict[str, Any], client: TmsClient) -> Outcome:
        """The customer said STOP, or took the change back, while its outcome was unknown.
        Look, but never resend: a resend could apply it for the first time after that."""
        withdrawn = WITHDRAWN in snap["evidence"]
        if snap["kind"] == "reattempt":
            try:
                match = find_timeline_match(client.get_shipment(snap["awb"]), snap["payload"], snap["first_sent_at"])
            except TmsError:
                match = None
            if match and match["matched_by"] == "reference":
                return Outcome("verified", evidence={"source": "timeline_reconcile", "entry": match},
                               events=[("action.reconciled_found", {"entry": match})])
        if withdrawn:
            return Outcome("uncertain", error="taken back by the customer; outcome unknown, not resent",
                           events=[("action.not_resent_after_change", {})], escalate="consent_changed")
        return Outcome("uncertain", error="customer stopped; outcome unknown, not resent",
                       events=[("action.not_resent_after_stop", {})], escalate="stopped_outcome_unknown")

    def _precheck(self, snap: dict[str, Any], client: TmsClient) -> Outcome | None:
        """Read the shipment before the first send. None means the write may go."""
        evidence = dict(snap["evidence"])
        checks = evidence.get("prechecks", 0) + 1
        evidence["prechecks"] = checks
        try:
            shipment = client.shipment_now(snap["awb"])
        except TmsRateLimited as exc:
            return Outcome("pending", evidence=evidence, next_in_s=exc.retry_after, error="pre-write check rate limited",
                           http_status=429, events=[("action.precheck_deferred", {"reason": "rate_limited"})])
        except TmsRejected as exc:
            return self._blocked(f"unreadable_http_{exc.status_code}")
        except TmsError as exc:
            return Outcome("pending", evidence=evidence, next_in_s=self._backoff(checks),
                           error=f"pre-write check failed: {exc}"[:200],
                           events=[("action.precheck_deferred", {"reason": type(exc).__name__})])
        if str(shipment.get("awb") or snap["awb"]) != snap["awb"]:
            return self._blocked("awb_mismatch")
        status = normalise(shipment.get("status"))
        if snap["kind"] == "rto" and status.startswith("RTO") and shipment.get("opted_out") is not True:
            # Already returning (another channel, or our own earlier write): nothing to send.
            return Outcome("verified", evidence={"source": "shipment_status", "status": status},
                           events=[("action.already_applied", {"status": status})])
        found = find_recorded(shipment, snap)
        if found:
            return self._recorded(found)
        if snap["kind"] == "address" and snap["first_sent_at"]:
            # One PIN code covers thousands of addresses. Another channel's address since
            # our send is neither taken for ours nor written over: a person looks.
            current = shipment.get("address")
            if not isinstance(current, dict) or str(current.get("pincode")) == str(snap["payload"]["pincode"]):
                if any(normalise(e.get("event")) == "ADDRESS_UPDATED"
                       and (at := _entry_time(e)) is not None and at >= snap["first_sent_at"]
                       for e in shipment_timeline(shipment)):
                    return Outcome("uncertain", error="address read-back inconclusive", escalate="address_conflict",
                                   events=[("action.address_unconfirmed", {})])
        blocker = write_blocker(shipment)
        if blocker:
            return self._blocked(blocker)
        held = standing_booking(shipment, ist_now(self.clock)) if snap["kind"] == "reattempt" else None
        if held == {}:
            return self._blocked("unreadable_booking")
        return self._held(held, snap["payload"]) if held else None

    def _held(self, held: dict[str, str], payload: dict[str, Any], pre_events: list | None = None) -> Outcome:
        """The TMS holds a booking that is not this write. Another one would send the courier twice."""
        if (held["date"], held["slot"]) != (payload.get("date"), payload.get("slot")):
            return replace(self._blocked(BOOKED_ELSEWHERE, pre_events), evidence={"standing": held})
        return Outcome("verified", evidence={"source": "standing_booking", "standing": held},
                       events=[*(pre_events or []), ("action.already_applied", held)])

    @staticmethod
    def _recorded(entry: dict[str, Any]) -> Outcome:
        return Outcome("verified", evidence={"source": "shipment_record", "entry": entry},
                       events=[("action.reconciled_found", {"entry": entry})])

    @staticmethod
    def _blocked(reason: str, pre_events: list | None = None) -> Outcome:
        return Outcome("failed", error=STALE_PREFIX + reason,
                       events=list(pre_events or []) + [("action.blocked_stale_state", {"reason": reason})])

    def _send(self, snap: dict[str, Any], client: TmsClient, *, previously_uncertain: bool,
              pre_events: list | None = None) -> Outcome:
        events = list(pre_events or [])
        retry_status = "uncertain" if previously_uncertain else "pending"
        blocker = self._begin_dispatch(snap, previously_uncertain)
        if blocker:
            if blocker == "slot_expired":
                events.append(("action.slot_expired", {}))
                if previously_uncertain:
                    return Outcome("uncertain", error=blocker, escalate="expired_unknown", events=events)
                return Outcome("cancelled", error=blocker, events=events)
            if blocker == "consent_changed":
                return Outcome("uncertain", error=blocker, escalate=blocker, events=events)
            if blocker == "newer_attempt":
                return self._blocked(blocker, events)
            if previously_uncertain:
                return self._reconcile_after_stop(snap, client)
            return Outcome("cancelled", events=[("action.cancelled", {"reason": "dispatch_withdrawn"})])
        try:
            if snap["kind"] == "reattempt":
                result = client.reattempt(snap["awb"], snap["payload"], snap["key"])
            elif snap["kind"] in ("address","rto","prepaid"):
                result = client.resolve(snap["awb"], snap["kind"], snap["payload"], snap["key"])
            elif snap["kind"] == "opt_out":
                result = client.opt_out(snap["awb"], snap["key"])
            else:
                return Outcome("failed", error=f"unknown action kind {snap['kind']}")
        except TmsRateLimited as exc:
            events.append(("action.rate_limited", {"retry_after_s": exc.retry_after}))
            return Outcome(retry_status, next_in_s=exc.retry_after, error=RATE_LIMITED, http_status=429, events=events)
        except TmsNotSent as exc:
            events.append(("action.not_sent", {"error": str(exc)}))
            return Outcome(retry_status, next_in_s=self._backoff(snap["attempt_count"]), error=str(exc), events=events)
        except TmsAmbiguous as exc:
            events.append(("action.outcome_unknown", {"error": str(exc), "http_status": exc.status_code}))
            refused = (exc.status_code or 0) >= 500 and snap["attempt_count"] >= REFUSED_FOR_GOOD
            if refused and client.move_to_test_tms(snap["awb"]):  # demo shipments only
                there = self._execute("reconcile", snap, client)  # a write the sandbox did make came along
                there.events = [*events, (MOVED, {}), *there.events]
                return there
            return Outcome("uncertain", next_in_s=self._backoff(snap["attempt_count"]), error=str(exc),
                           http_status=exc.status_code, events=events)
        except TmsRejected as exc:
            if previously_uncertain and exc.status_code in (409, 422):
                # An earlier attempt may have been applied; never fail without checking.
                events.append(("action.rejected_after_uncertain", {"http_status": exc.status_code, "code": exc.code}))
                return Outcome("uncertain", next_in_s=self._backoff(snap["attempt_count"]), error=str(exc),
                               http_status=exc.status_code, events=events)
            events.append(("action.rejected", {"http_status": exc.status_code, "code": exc.code}))
            return Outcome("failed", error=str(exc), http_status=exc.status_code, events=events)

        body = _receipt(result.body, snap["payload"])
        evidence = {"source": "tms_response", "http_status": result.status_code, "replayed": result.replayed, "response": body}
        events.append(("action.acknowledged", {"http_status": result.status_code, "replayed": result.replayed}))
        if result.body.get("awb", snap["awb"]) != snap["awb"]:
            return self._blocked("awb_mismatch", events)
        if snap["kind"] != "reattempt":
            return Outcome("verified", http_status=result.status_code, evidence=evidence, events=events)
        if result.body.get("next_attempt") and not _same_slot(result.body["next_attempt"], snap["payload"]):
            return self._blocked("response_mismatch", events)
        # Confirm in the shipment record; if that read fails, the worker verifies later.
        snap = {**snap, "evidence": evidence}
        verify = self._verify(snap, client)
        verify.events = events + verify.events
        verify.http_status = result.status_code
        return verify

    def _verify(self, snap: dict[str, Any], client: TmsClient) -> Outcome:
        evidence = dict(snap.get("evidence") or {})
        checks = int(evidence.get("verify_checks", 0)) + 1
        evidence["verify_checks"] = checks
        try:
            shipment = client.get_shipment(snap["awb"], spare=True)
        except TmsRateLimited as exc:
            return Outcome("acknowledged", next_in_s=max(exc.retry_after, self._read_backoff(checks)), evidence=evidence)
        except TmsError:
            return Outcome("acknowledged", next_in_s=self._read_backoff(checks), evidence=evidence)
        if shipment.get("awb", snap["awb"]) != snap["awb"]:
            return self._blocked("awb_mismatch")
        match = find_timeline_match(shipment, snap["payload"], snap["first_sent_at"])
        if match and (match["matched_by"] == "reference" or
                      _same_slot(evidence.get("response", {}).get("next_attempt"), snap["payload"])):
            evidence["timeline"] = match
            return self._verified(snap, shipment, evidence, match, "action.verified")
        return Outcome("acknowledged", next_in_s=self._read_backoff(checks), evidence=evidence,
                       events=[("action.verify_pending", {"checks": checks})])

    @staticmethod
    def _verified(snap: dict, shipment: dict, evidence: dict, match: dict, event: str) -> Outcome:
        events = [(event, {"entry": match})]
        if match["matched_by"] == "reference":
            rival = rival_booking(shipment, snap["payload"], snap["first_sent_at"])
            if rival:
                evidence["rival"] = rival
                events.append(("action.second_booking", rival))
        return Outcome("verified", evidence=evidence, events=events)

    def _begin_dispatch(self, snap: dict, resend: bool) -> str | None:
        """Check the lease and STOP again after network I/O, in the same lock
        order as a customer turn. Never hold a database lock over the POST."""
        now = self.clock.now()
        with self.sf.begin() as session:
            cid = snap["conversation_id"]
            if cid and snap["kind"] != "opt_out":
                conv = session.get(Conversation, cid, with_for_update=True)
                if conv is None or conv.opted_out:
                    return "withdrawn"
            action = session.get(Action, snap["id"], with_for_update=True)
            if action is None or action.lease_owner != self.worker_id:
                return "withdrawn"
            if action.kind != "opt_out" and not session.scalar(
                select(Ndr.id).where(Ndr.id == action.ndr_pk, Ndr.id == latest_attempt())
            ):
                return "newer_attempt"
            if action.escalated:
                return "consent_changed"
            if action.kind == "reattempt":
                day = date.fromisoformat(action.payload["date"])
                if check_booking(day, action.payload["slot"], ist_now(self.clock)):
                    return "slot_expired"
            action.attempt_count += 1
            action.first_sent_at = action.first_sent_at or now
            action.last_attempt_at = action.updated_at = now
            snap.update(attempt_count=action.attempt_count, first_sent_at=action.first_sent_at)
            audit.record(session, self.clock, kind="action.attempt", attempt=action.attempt_count, resend=resend,
                         worker=self.worker_id, tenant_id=action.tenant_id, ndr_pk=action.ndr_pk,
                         conversation_id=action.conversation_id, action_id=action.id)
            return None

    def _backoff(self, attempt: int) -> float:
        base = min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** max(0, attempt - 1)))
        return base * self.rng.uniform(0.5, 1.0)

    def _read_backoff(self, checks: int) -> float:
        base = min(READ_BACKOFF_CAP_S, READ_BACKOFF_BASE_S * (2 ** max(0, checks - 1)))
        return base * self.rng.uniform(0.5, 1.0)

    # -- persist outcome ---------------------------------------------------
    def _apply(self, action_id: uuid.UUID, mode: str, outcome: Outcome) -> None:
        now = self.clock.now()
        with self.sf.begin() as session:
            cid = session.scalar(select(Action.conversation_id).where(Action.id == action_id))
            if cid:
                session.get(Conversation, cid, with_for_update=True)
            action = session.get(Action, action_id, with_for_update=True)
            assert action is not None
            ctx = dict(tenant_id=action.tenant_id, ndr_pk=action.ndr_pk, conversation_id=action.conversation_id, action_id=action.id)
            if action.lease_owner != self.worker_id:
                # Our lease expired and another worker took over; it will reconcile.
                audit.record(session, self.clock, kind="action.stale_result_dropped", worker=self.worker_id,
                             outcome=outcome.status, **ctx)
                return
            for kind, detail in outcome.events:
                audit.record(session, self.clock, kind=kind, **detail, **ctx)

            previous = action.status
            action.status = outcome.status
            action.last_error = outcome.error
            if outcome.http_status is not None:
                action.last_http_status = outcome.http_status
            if outcome.evidence is not None:
                action.evidence = outcome.evidence
            action.lease_owner = None
            action.lease_expires_at = None
            action.updated_at = now
            action.next_attempt_at = now + timedelta(seconds=outcome.next_in_s) if outcome.next_in_s is not None else None

            if outcome.status in ("verified", "failed", "cancelled"):
                action.settled_at = now
                action.next_attempt_at = None
            elif outcome.escalate:
                action.escalated = True
                action.next_attempt_at = None
                audit.record(session, self.clock, kind="action.escalated", reason=outcome.escalate, **ctx)
            elif outcome.status in ("pending", "uncertain") and max(action.attempt_count, _checks(action, "prechecks")) >= self.max_attempts:
                action.escalated = True
                action.next_attempt_at = None
                audit.record(session, self.clock, kind="action.escalated", reason="max_attempts",
                             attempts=action.attempt_count, last_error=action.last_error, **ctx)
            elif outcome.status == "uncertain" and _checks(action, "reconcile_checks") >= MAX_READ_CHECKS:
                # The timeline stayed unreadable: a person decides, nothing is resent blind.
                action.escalated = True
                action.next_attempt_at = None
                audit.record(session, self.clock, kind="action.escalated", reason="reconcile_unavailable",
                             checks=_checks(action, "reconcile_checks"), last_error=action.last_error, **ctx)
            elif outcome.status == "acknowledged" and _checks(action, "verify_checks") >= MAX_READ_CHECKS:
                # The TMS said 2xx but the write never appeared in the timeline.
                # The customer was told on the acknowledgement; the desk checks it.
                action.escalated = True
                action.next_attempt_at = None
                audit.record(session, self.clock, kind="action.escalated", reason="not_in_timeline",
                             checks=_checks(action, "verify_checks"), **ctx)
            if outcome.status == "verified" and previous != "verified":
                if action.kind == "rto":
                    self._record_return(session, action, ctx, now)
                audit.record(session, self.clock, kind="action.settled", status="verified", **ctx)
            elif outcome.status == "failed":
                audit.record(session, self.clock, kind="action.settled", status="failed", **ctx)

            log.info("action %s %s -> %s (attempt %s)", action.id, previous, action.status, action.attempt_count)
            notify = (action.status in ("acknowledged", "verified", "failed") or action.escalated
                      or (action.status == "cancelled" and outcome.error == "slot_expired"))
            if notify and self.on_settled is not None:
                self.on_settled(session, action)

    def _record_return(self, session: Session, action: Action, ctx: dict, now: datetime) -> None:
        """An explicit TMS return status is already a final outcome. A bare 2xx is not."""
        evidence = action.evidence or {}
        status = evidence.get("status") or (evidence.get("response") or {}).get("status")
        if status not in RETURN_STATES and status != "RETURNED":
            return
        ndr = session.scalar(
            select(Ndr).where(Ndr.id == action.ndr_pk, Ndr.id == latest_attempt()).with_for_update()
        )
        if ndr and not is_terminal(ndr.tms_status):
            ndr.tms_status = status.upper()
            ndr.updated_at = now
            audit.record(session, self.clock, kind="shipment." + status.lower(), **ctx)
