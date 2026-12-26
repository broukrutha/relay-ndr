"""What is in a parcel and who brings it, as the chat and the desk show them.

The TMS sends an item's name, SKU and quantity, never a picture. A brand can
give the address of its product photos in the brand settings; without one, the
pages show a plain parcel. Test orders of the demo account get a sample photo,
labelled as one: a stock photo on a real order would show the wrong product.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote, urlsplit

from relay.core.crypto import Vault
from relay.db.models import Ndr

SKU = "{sku}"
# The photos in web/goods, with the words of a product name that ask for them.
_SAMPLES = {
    "kurta": re.compile(r"(?i)\bkurtas?\b"),
    "bedsheet": re.compile(r"(?i)\bbed ?sheets?\b"),
    "shoes": re.compile(r"(?i)\bshoes?\b"),
    "bottle": re.compile(r"(?i)\bwater bottles?\b"),
    "tshirt": re.compile(r"(?i)\bt[- ]?shirts?\b"),
    "facewash": re.compile(r"(?i)\bface ?wash\b"),
    "earbuds": re.compile(r"(?i)\bear ?buds?\b"),
    "trimmer": re.compile(r"(?i)\btrimmers?\b"),
    "pillow": re.compile(r"(?i)\bpillows?\b(?! covers?)"),
    "lipstick": re.compile(r"(?i)\blipsticks?\b"),
}


def sample_photo(name: str | None) -> str | None:
    return next((f"/assets/goods/{kind}.webp" for kind, words in _SAMPLES.items() if words.search(name or "")), None)


def items(ndr: Ndr, photos: str | None, demo: bool = False) -> list[dict[str, Any]]:
    """`photos` is the brand's own picture address. `demo`: a test order, which may show a sample photo."""
    listed = ndr.items or ([{"name": ndr.item}] if ndr.item else [])
    return [_item(item["name"], item.get("qty") or 1, item.get("sku"), photos, demo) for item in listed]


def _item(name: str, qty: int, sku: str | None, photos: str | None, demo: bool) -> dict[str, Any]:
    own = photos.replace(SKU, quote(sku, safe="")) if photos and sku else None
    sample = sample_photo(name) if demo and not own else None
    return {"name": name, "qty": qty, "sku": sku, "photo": own or sample, "sample": sample is not None}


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
