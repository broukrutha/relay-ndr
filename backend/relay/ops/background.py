"""Is the work that nobody watches being done?

Every pass leaves its time here. What should have gone out by now and has not is
counted, so that a stopped scheduler is seen before a customer notices: on the
desk, in /healthz, and by the scheduled job itself, which fails and so sends an email.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from relay.conversation.engine import Engine
from relay.core.clock import Clock
from relay.db.models import Action, Conversation, Heartbeat
from relay.ops import outcomes
from relay.writeback.runner import CLAIMABLE

MAINTENANCE = "maintenance"
NOTE_EVERY = timedelta(seconds=30)  # an open desk runs a pass every other second
LATE = timedelta(minutes=10)


def beat(sf: sessionmaker, clock: Clock) -> bool:
    """Leave the time of this pass. False when one was noted a moment ago."""
    now = clock.now()
    note = insert(Heartbeat).values(name=MAINTENANCE, at=now)
    note = note.on_conflict_do_update(index_elements=["name"], set_={"at": now}, where=Heartbeat.at <= now - NOTE_EVERY)
    with sf.begin() as session:
        return session.scalar(note.returning(Heartbeat.name)) is not None


def run(engine: Engine, *, max_actions: int, budget_s: float) -> dict[str, int]:
    """One pass: what is due goes out first, then one look at how a booked delivery ended."""
    done = engine.maintain(max_actions=max_actions, budget_s=budget_s)
    done["outcomes"] = outcomes.collect(engine) if beat(engine.sf, engine.clock) else 0
    return done


def overdue(session: Session, now: datetime, scope=None) -> dict[str, Any]:
    """Changes and reminders that wait although their time was more than LATE ago."""
    scope = true() if scope is None else scope
    waits_since = func.coalesce(Action.next_attempt_at, Action.created_at)
    free = or_(Action.lease_expires_at.is_(None), Action.lease_expires_at <= now)
    changes = session.execute(
        select(func.count(), func.min(waits_since))
        .select_from(Action)
        .join(Conversation, Action.conversation_id == Conversation.id)
        .where(scope, Action.status.in_(CLAIMABLE), Action.escalated.is_(False), free, waits_since < now - LATE)
    ).one()
    reminders, handoffs = session.execute(
        select(func.count(), func.count().filter(Conversation.reminder_count > 0))
        .select_from(Conversation).where(and_(scope, Conversation.followup_due_at < now - LATE))
    ).one()
    return {
        "first_reminders": reminders - handoffs,
        "handoffs": handoffs,
        "changes": changes[0],
        "oldest_change_s": round((now - changes[1]).total_seconds()) if changes[1] else None,
        "reminders": reminders,
    }


def health(session: Session, clock: Clock) -> dict[str, Any]:
    now = clock.now()
    last = session.scalar(select(Heartbeat.at).where(Heartbeat.name == MAINTENANCE))
    late = overdue(session, now)
    return {
        "last_pass_s": max(0, round((now - last).total_seconds())) if last else None,
        "overdue": late,
        "behind": bool(late["changes"] or late["reminders"]),
    }
