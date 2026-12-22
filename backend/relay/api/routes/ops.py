"""Desk (operations) API. Authenticated with OPS_TOKEN, never a tenant key."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, or_, select

from relay.api.deps import get_engine, require_ops
from relay.api.schemas import DoneRequest, SolveRequest, TakeoverRequest
from relay.conversation.engine import ConversationNotFound, Engine
from relay.db.models import Action, Conversation, Ndr
from relay.ops import resolve
from relay.ops.timeline import conversation_summary, conversation_view

router = APIRouter(prefix="/api/ops", tags=["ops"], dependencies=[Depends(require_ops)])


class QueueFilter:
    """The desk's filters. `view` is a tab, `q` any part of an AWB or brand name."""

    def __init__(
        self,
        view: str | None = None,
        q: str | None = None,
        state: str | None = None,
        awb: str | None = None,
        limit: int = 100,
        offset: int = 0,
        brand: str | None = None,
        language: str | None = None,
        reason: str | None = None,
    ) -> None:
        self.view = view if view in ("needs", "active", "done") else None
        self.limit, self.offset = min(max(limit, 1), 500), max(0, offset)
        self.where = [
            column == value
            for column, value in (
                (Conversation.state, state),
                (Ndr.awb, awb),
                (Ndr.brand, brand),
                (Conversation.language, language),
                (Ndr.reason_code, reason),
            )
            if value
        ]
        if q and q.strip():
            text = q.strip()
            self.where.append(or_(Ndr.awb.icontains(text, autoescape=True), Ndr.brand.icontains(text, autoescape=True)))


@router.get("/conversations")
def ops_list(wanted: QueueFilter = Depends(), engine: Engine = Depends(get_engine)) -> dict:
    return queue(engine.sf, wanted)


def queue(sf, wanted: QueueFilter, *, tenant_id: str | None = None) -> dict:
    where = [Conversation.tenant_id == tenant_id if tenant_id else Conversation.channel != "demo", *wanted.where]
    with sf() as session:
        tab = resolve.view_of()
        query = select(Conversation, Ndr, tab).join(Ndr, Conversation.ndr_pk == Ndr.id).where(*where)
        if wanted.view:
            query = query.where(tab == wanted.view)
        # Work first: people who need someone, the longest wait on top; then the newest.
        waiting = case((resolve.needs_person(), Conversation.updated_at))
        rows = session.execute(
            query.order_by(waiting.asc().nulls_last(), Conversation.updated_at.desc(), Conversation.id)
            .offset(wanted.offset)
            .limit(wanted.limit)
        ).all()
        counts = resolve.counts(session, *where)
        # Fetch actions once for the page. Never load transcripts for the queue.
        by_ndr: dict[UUID, list[Action]] = {ndr.id: [] for _, ndr, _ in rows}
        for action in session.scalars(
            select(Action).where(Action.ndr_pk.in_(list(by_ndr))).order_by(Action.created_at, Action.id)
        ):
            by_ndr[action.ndr_pk].append(action)
        items = [{**conversation_summary(conv, ndr, by_ndr[ndr.id]), "view": view} for conv, ndr, view in rows]
        return {"items": items, "counts": counts}


@router.get("/conversations/{conversation_id}")
def ops_detail(conversation_id: str, engine: Engine = Depends(get_engine)) -> dict:
    with engine.sf() as session:
        conv = session.get(Conversation, conversation_id)
        if conv is None:
            raise HTTPException(status_code=404)
        return conversation_view(session, conv, engine.clock)


def _press(button: Callable):
    try:
        return button()
    except ConversationNotFound:
        raise HTTPException(status_code=404) from None
    except resolve.Invalid as why:
        raise HTTPException(status_code=422, detail=str(why)) from None
    except resolve.Refused as why:
        raise HTTPException(status_code=409, detail=str(why)) from None


@router.post("/conversations/{conversation_id}/takeover")
def ops_takeover(conversation_id: str, body: TakeoverRequest, engine: Engine = Depends(get_engine)) -> dict:
    _press(lambda: engine.set_takeover(conversation_id, body.agent, True))
    return {"ok": True}


@router.post("/conversations/{conversation_id}/release")
def ops_release(conversation_id: str, body: TakeoverRequest, engine: Engine = Depends(get_engine)) -> dict:
    _press(lambda: engine.set_takeover(conversation_id, body.agent, False))
    return {"ok": True}


@router.post("/conversations/{conversation_id}/resolve")
def ops_resolve(conversation_id: str, body: SolveRequest, engine: Engine = Depends(get_engine)) -> dict:
    action = _press(
        lambda: resolve.solve(
            engine,
            conversation_id,
            body.action,
            agent=body.agent,
            day=body.date,
            slot=body.slot,
            address=body.address.model_dump() if body.address else None,
        )
    )
    return {"status": action.status}


@router.post("/conversations/{conversation_id}/recheck")
def ops_recheck(conversation_id: str, body: TakeoverRequest, engine: Engine = Depends(get_engine)) -> dict:
    return {"status": _press(lambda: resolve.recheck(engine, conversation_id, agent=body.agent)).status}


@router.post("/conversations/{conversation_id}/done")
def ops_done(conversation_id: str, body: DoneRequest, engine: Engine = Depends(get_engine)) -> dict:
    _press(lambda: resolve.finish(engine, conversation_id, agent=body.agent, checked=body.checked))
    return {"ok": True}
