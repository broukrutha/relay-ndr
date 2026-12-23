"""What is in a parcel and who brings it, as the chat and the desk show them.

The TMS sends an item's name, SKU and quantity, never a picture. A brand can
give the address of its product pictures in the brand settings; without one,
the pages show a drawing of that kind of product and say so.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, urlsplit

from relay.core.crypto import Vault
from relay.db.models import Ndr

SKU = "{sku}"
# The first that fits wins, so "pillow cover" is bedding and "T-shirt" is no shirt.
_DRAWINGS = (
    ("tshirt", r"t[ -]?shirts?|tees?|polo|jersey"),
    ("kurta", r"kurt[ais]+|kurta set|sherwani|kameez|saree|sari|dupatta|lehenga|dress(?:es)?|gown|tunic"),
    ("shirt", r"shirts?|jackets?|hoodies?|sweaters?|sweatshirts?|blazers?|coats?|tops?|blouses?"),
    ("trousers", r"jeans|trousers?|pants?|joggers?|shorts?|leggings?|chinos?|pyjamas?|pajamas?"),
    ("shoes", r"shoes?|sneakers?|sandals?|slippers?|heels?|boots?|loafers?|footwear"),
    ("glasses", r"glasses|sunglasses|spectacles|eyeglasses|specs|goggles|lens(?:es)?|frames?"),
    ("trimmer", r"trimmers?|shavers?|razors?|clippers?|grooming"),
    ("earbuds", r"ear ?buds?|earphones?|air ?dopes?|tws|neckbands?"),
    ("headphones", r"headphones?|headsets?"),
    ("watch", r"watch(?:es)?|smart ?watch(?:es)?|bands?"),
    ("phone", r"phones?|mobiles?|smartphones?"),
    ("bedsheet", r"bed ?sheets?|bed ?linen|comforters?|blankets?|quilts?|duvets?|curtains?|towels?|covers?"),
    ("pillow", r"pillows?|cushions?|mattress(?:es)?"),
    ("lipstick", r"lipsticks?|lip ?(?:balms?|gloss|tints?|crayons?|colou?rs?)|kajal|mascara|eyeliners?"),
    ("tube", r"face ?wash|facewash|creams?|lotions?|gels?|sunscreens?|toothpastes?|cleansers?|scrubs?|moisturi[sz]ers?"),
    ("dropper", r"serums?|perfumes?|oils?|essential"),
    ("bottle", r"bottles?|flasks?|shampoos?|conditioners?|tumblers?"),
    ("bag", r"bags?|backpacks?|handbags?|totes?|luggage|wallets?|purses?"),
    ("book", r"books?|notebooks?|diar(?:y|ies)|planners?"),
)
_DRAWING = [(name, re.compile(rf"(?i)\b(?:{words})\b")) for name, words in _DRAWINGS]


def drawing(name: str | None) -> str:
    """The drawing that suits a product name; "parcel" when none does."""
    return next((kind for kind, words in _DRAWING if words.search(name or "")), "parcel")


def items(ndr: Ndr, photos: str | None) -> list[dict[str, Any]]:
    listed = ndr.items or ([{"name": ndr.item}] if ndr.item else [])
    return [
        {
            "name": item["name"],
            "qty": item.get("qty") or 1,
            "sku": item.get("sku"),
            "drawing": drawing(item["name"]),
            "photo": photos.replace(SKU, quote(item["sku"], safe="")) if photos and item.get("sku") else None,
        }
        for item in listed
    ]


def photo_address(value: str | None) -> str | None:
    """A brand's picture address, checked: https, a public host name, {sku} in the path."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        parts = urlsplit(value.replace(SKU, "sku"))
        host, port = parts.hostname or "", parts.port
    except ValueError:
        raise ValueError("This is not a web address.") from None
    if parts.scheme != "https" or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,24}", host) or parts.username or port:
        raise ValueError("Use an address that starts with https:// and a host name.")
    if value.count(SKU) != 1 or SKU in value.split("/", 3)[2] or re.search(r"[\s\"'<>\\]", value):
        raise ValueError("Put {sku} once in the address, where the item's SKU goes.")
    return value


def courier(vault: Vault, ndr: Ndr) -> dict[str, Any] | None:
    """Who brings the parcel, once the desk has named someone."""
    if not ndr.courier_enc:
        return None
    named = vault.decrypt_json(ndr.courier_enc)
    return {"name": named["name"], "phone": named.get("phone"), "example": bool(named.get("example"))}
