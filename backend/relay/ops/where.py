"""What Relay can say about the place where somebody stands: used by the order page, the chat and the desk."""

from __future__ import annotations

from typing import Any

from relay.conversation import languages, templates
from relay.conversation.engine import ConversationNotFound, Engine
from relay.core.place import digipin
from relay.db.models import Conversation, Tenant
from relay.integrations import maps
from relay.ops.resolve import Refused, delivers_to


def around(engine: Engine, cid: str, lat: float, lon: float, language: str | None = None, *, chat: bool = False) -> dict[str, Any]:
    """The exact place, the address the map has for it, and whether the courier
    serves its PIN code. The address is None when no map answers. `map` says which one
    did, because it is named beside its answer. In the `chat` the address becomes a
    message to Relay, which some maps do not allow."""
    with engine.sf() as session:
        conv = session.get(Conversation, cid)
        if conv is None:
            raise ConversationNotFound(cid)
        language = language if language in languages.supported() else conv.language
        tenant_id, demo = conv.tenant_id, session.get(Tenant, conv.tenant_id).practice_tag is not None
    address = maps.address_at(engine, tenant_id, lat, lon, demo=demo, chat=chat)
    asked = address.pop("map") if address else None
    delivers = None
    if address and address["pincode"]:
        try:
            delivers = delivers_to(engine, cid, address["pincode"])
        except Refused:  # not six digits, or the TMS is busy: checked again when the address is saved
            pass
    return {
        "digipin": digipin(lat, lon), "address": address, "map": asked, "delivers": delivers,
        "problem": templates.texts(language)["pin"] if delivers is False else None,  # in the customer's language
    }
