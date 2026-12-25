"""Orders inside the company's own app.

The company's app server asks here what to show on an order page and sends the
changes its signed-in customer confirms there. The demo account (preview.py)
uses the same two routes for its own shipments. See docs/your-app.md.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException

from relay.api.deps import get_engine, require_app
from relay.api.routes.ops import Desk
from relay.api.schemas import OrderChange, Where
from relay.conversation import languages
from relay.conversation.engine import ConversationNotFound, Engine
from relay.db.models import Ndr
from relay.ops import orders, resolve
from relay.ops.where import around


def order_routes(prefix: str, access: Callable[..., Desk], *, elsewhere: bool = False) -> APIRouter:
    """elsewhere: the answer is shown on the company's own site, so its link is a full address."""
    router = APIRouter(prefix=prefix + "/orders", tags=["orders"])

    def one(desk: Desk, awb: str) -> dict:
        with desk.engine.sf() as session:
            found = orders.orders(session, desk.engine, desk.scope, Ndr.awb == awb)
        if not found:
            raise HTTPException(404, detail="No delivery of this order needs attention.")
        order = found[0]
        if elsewhere and order["chat"]:
            order["chat"] = desk.engine.settings.public_url.rstrip("/") + order["chat"]
        return order

    @router.get("/{awb}")
    def read(awb: str, desk: Desk = Depends(access)) -> dict:
        return one(desk, awb)

    @router.post("/{awb}/changes")
    def change(awb: str, body: OrderChange, desk: Desk = Depends(access)) -> dict:
        order = one(desk, awb)
        language = body.language if body.language in languages.supported() else order["language"]
        try:
            resolve.solve(
                desk.engine, order["id"], body.change, agent=None,
                day=body.date, slot=body.slot, address=body.address.model_dump() if body.address else None,
            )
        except ConversationNotFound:
            raise HTTPException(404) from None
        except resolve.Refused as why:
            status = 422 if isinstance(why, resolve.Invalid) else 409
            raise HTTPException(status, detail=orders.explain(why, language)) from None
        return one(desk, awb)

    @router.post("/{awb}/where")
    def where(awb: str, body: Where, desk: Desk = Depends(access)) -> dict:
        """"Use my current location": the address around the customer's position."""
        return around(desk.engine, one(desk, awb)["id"], body.lat, body.lon, body.language)

    return router


def company(engine: Engine = Depends(get_engine)) -> Desk:
    return Desk(engine)


router = APIRouter(dependencies=[Depends(require_app)])
router.include_router(order_routes("/api/app", company, elsewhere=True))
