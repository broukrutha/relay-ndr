"""Who has a chat open, how far they have read, and who is typing.

Small overwritable facts, not an audit record. They decide what the other side
sees ("online", "typing", "seen") and whether a notification is still needed.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from relay.core.clock import Clock
from relay.db.models import Message, Presence

Side = Literal["customer", "desk"]
ONLINE = timedelta(seconds=45)  # pages check in at least every 25 s while visible
CHECK_IN = timedelta(seconds=15)  # do not rewrite the row more often than this
TYPING = timedelta(seconds=6)


def _write(session: Session, conversation_id: str, values: dict[str, Any], *, shows: Any = None, only_if: Any = None) -> None:
    """Upsert. `shows`: when the other side should see it at once (default: always).
    A `_seen` value never goes backwards."""
    changes = {k: func.greatest(getattr(Presence, k), v) if k.endswith("_seen") else v for k, v in values.items()}
    changed_at = func.now() if shows is None else case((shows, func.now()), else_=Presence.changed_at)
    session.execute(
        insert(Presence)
        .values(conversation_id=conversation_id, **values)
        .on_conflict_do_update(
            index_elements=[Presence.conversation_id], set_={**changes, "changed_at": changed_at}, where=only_if
        )
    )


def here(sf: sessionmaker, clock: Clock, conversation_id: str, side: Side, seen: int = 0) -> None:
    """The page is open and visible, and everything up to message `seen` is on screen."""
    now = clock.now()
    at, read = getattr(Presence, f"{side}_at"), getattr(Presence, f"{side}_seen")
    with sf.begin() as session:
        if seen:  # never past what exists: `seen` comes from a browser
            newest = select(func.max(Message.id)).where(Message.conversation_id == conversation_id)
            seen = min(seen, session.scalar(newest) or 0)
        news = or_(at.is_(None), at < now - ONLINE, read < seen)
        _write(
            session,
            conversation_id,
            {f"{side}_at": now, f"{side}_seen": seen},
            shows=news,
            only_if=or_(news, at < now - CHECK_IN),
        )


def left(sf: sessionmaker, clock: Clock, conversation_id: str, side: Side) -> None:
    """The page was closed or hidden: notifications take over at once."""
    with sf.begin() as session:
        row = session.get(Presence, conversation_id, with_for_update=True)
        if row is not None and getattr(row, f"{side}_at"):
            _write(session, conversation_id, {f"{side}_at": clock.now() - ONLINE, f"{side}_typing_at": None})


def typing(sf: sessionmaker, clock: Clock, conversation_id: str, side: Side) -> None:
    now = clock.now()
    with sf.begin() as session:
        _write(session, conversation_id, {f"{side}_typing_at": now, f"{side}_at": now})


def sent(session: Session, conversation_id: str, side: Side) -> None:
    """The message this side was writing is stored: call this in the same transaction."""
    typing_at = getattr(Presence, f"{side}_typing_at")
    session.execute(
        update(Presence)
        .where(Presence.conversation_id == conversation_id, typing_at.is_not(None))
        .values({typing_at.key: None})
        .execution_options(synchronize_session=False)
    )


def _recent(at: datetime | None, now: datetime, span: timedelta) -> bool:
    return at is not None and at > now - span


def view(session: Session, clock: Clock, conversation_id: str, side: Side) -> dict[str, Any]:
    """What this side may know about the other: "customer" asks about the customer."""
    row = session.get(Presence, conversation_id)
    now = clock.now()
    at = getattr(row, f"{side}_at") if row else None
    typing_at = getattr(row, f"{side}_typing_at") if row else None
    online = _recent(at, now, ONLINE)
    return {
        "online": online,
        # When they last typed, not only that they do: each new signal keeps the line on the page.
        "typing": typing_at.isoformat() if online and _recent(typing_at, now, TYPING) else None,
        "seen": getattr(row, f"{side}_seen") if row else 0,
        # To the minute: the page does not need more, and it keeps the view stable.
        "last": at.replace(second=0, microsecond=0).isoformat() if at and not online else None,
    }
