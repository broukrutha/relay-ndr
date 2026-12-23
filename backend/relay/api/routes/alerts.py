"""Switching notifications on and off: for one chat, or for a desk."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse

from relay.api.deps import get_engine
from relay.api.routes.chat import require_chat
from relay.api.routes.ops import Desk, company
from relay.api.routes.preview import visitor
from relay.api.schemas import CodeInput, EmailInput, PushInput
from relay.conversation.engine import Engine
from relay.conversation.languages import supported
from relay.conversation.phrases import phrase
from relay.db.models import Conversation
from relay.notifications.alerts import Alerts, Refused, chat_scope, desk_scope


@dataclass(frozen=True)
class Place:
    """Which notifications a caller may change."""

    alerts: Alerts
    scope: str
    conversation_id: str | None = None
    practice_tenant: str | None = None


def chat_place(cid: str = Depends(require_chat), engine: Engine = Depends(get_engine)) -> Place:
    with engine.sf() as session:
        conv = session.get(Conversation, cid)
        if conv is None:
            raise HTTPException(404)
        practice = conv.tenant_id if conv.channel == "demo" else None
    return Place(engine.alerts, chat_scope(cid), cid, practice)


def company_place(desk: Desk = Depends(company)) -> Place:
    return Place(desk.engine.alerts, desk_scope())


def practice_place(desk: Desk = Depends(visitor)) -> Place:
    if desk.tenant_id is None:
        raise HTTPException(409, detail="Create a shipment first.")
    return Place(desk.engine.alerts, desk_scope(desk.tenant_id), practice_tenant=desk.tenant_id)


def _try(change: Callable[[], Any]) -> Any:
    try:
        return change()
    except Refused as why:
        raise HTTPException(status_code=409, detail=str(why)) from None


def alert_routes(prefix: str, where: Callable[..., Place]) -> APIRouter:
    routes = APIRouter(prefix=prefix + "/alerts", tags=["alerts"])

    def state(place: Place) -> dict[str, Any]:
        with place.alerts.sf() as session:
            return place.alerts.state(session, place.scope)

    @routes.get("")
    def read(place: Place = Depends(where)) -> dict:
        return state(place)

    @routes.post("/push")
    def push_on(body: PushInput, place: Place = Depends(where)) -> dict:
        _try(lambda: place.alerts.push_on(
            place.scope, body.endpoint, body.p256dh, body.auth, conversation_id=place.conversation_id
        ))
        return state(place)

    @routes.post("/push/off")
    def push_off(body: PushInput, place: Place = Depends(where)) -> dict:
        place.alerts.push_off(place.scope, body.endpoint)
        return state(place)

    @routes.post("/email")
    def email_start(body: EmailInput, place: Place = Depends(where)) -> dict:
        sent_to = _try(lambda: place.alerts.email_start(
            place.scope, body.address, conversation_id=place.conversation_id, practice_tenant=place.practice_tenant
        ))
        return {**state(place), "sent_to": sent_to}

    @routes.post("/email/confirm")
    def email_confirm(body: CodeInput, place: Place = Depends(where)) -> dict:
        _try(lambda: place.alerts.email_confirm(place.scope, body.code))
        return state(place)

    @routes.post("/email/off")
    def email_off(place: Place = Depends(where)) -> dict:
        place.alerts.email_off(place.scope)
        return state(place)

    return routes


router = APIRouter()
router.include_router(alert_routes("/api/chat/{cid}", chat_place))
router.include_router(alert_routes("/api/ops", company_place))
practice = alert_routes("/api/preview", practice_place)

STOP_PAGE = """<!doctype html><html lang="{lang}" dir="{dir}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Relay emails</title><link rel="stylesheet" href="/assets/base.css?v={version}">
<style>main{{max-width:440px;margin:18vh auto;padding:0 24px}}h1{{font-size:26px;margin-bottom:10px}}p{{color:var(--ink-soft);margin-bottom:22px}}</style></head>
<body><main><h1>{title}</h1><p>{text}</p>{form}</main></body></html>"""


def _stop_page(title: str, text: str, form: str = "", status: int = 200, language: str = "en") -> HTMLResponse:
    from relay.api.routes.pages import HEADERS, version

    return HTMLResponse(
        STOP_PAGE.format(
            lang=supported()[language].locale, dir="rtl" if supported()[language].rtl else "ltr",
            version=version(), title=escape(title), text=escape(text), form=form,
        ),
        status_code=status,
        headers={**HEADERS, "Cache-Control": "no-store"},
    )


@router.api_route("/stop-emails/{token}", methods=["GET", "POST"])
def stop_emails(token: str, request: Request, engine: Engine = Depends(get_engine)) -> HTMLResponse:
    """GET only asks (mail scanners open links); POST stops, also for the
    one-click button that mail apps show (RFC 8058)."""
    act = request.method == "POST"
    language = engine.alerts.stop_by_link(token, act=act)
    if language is None:
        return _stop_page("This link is not valid", "Open it from the latest email.", status=404)
    if act:
        return _stop_page(phrase("stopped_title", language), phrase("stopped_text", language), language=language)
    button = escape(phrase("stop_emails", language))
    return _stop_page(
        phrase("stop_title", language),
        phrase("stop_text", language),
        f'<form method="post"><button class="button primary">{button}</button></form>',
        language=language,
    )
