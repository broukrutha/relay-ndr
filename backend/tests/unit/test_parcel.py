"""Pictures of products: the brand's own where there is one, else a drawing."""

import re
from pathlib import Path

import pytest

from relay.db.models import Ndr
from relay.ingestion.poller import listed
from relay.ops import parcel

WEB = Path(parcel.__file__).resolve().parents[1] / "web"


@pytest.mark.parametrize(
    "name, kind",
    [
        ("Kurta", "kurta"), ("Cotton T-shirt", "tshirt"), ("Men's Oversized Tee", "tshirt"), ("Formal shirt", "shirt"),
        ("Trimmer", "trimmer"), ("Wireless earbuds", "earbuds"), ("Pillow", "pillow"), ("Pillow covers, set of 2", "bedsheet"),
        ("Face wash", "tube"), ("Lipstick", "lipstick"), ("Vitamin C Serum", "dropper"), ("Water Bottle", "bottle"),
        ("Blue light glasses", "glasses"), ("Running shoes", "shoes"), ("Smartwatch", "watch"), ("Slim jeans", "trousers"),
        ("Mystery thing", "parcel"), ("", "parcel"), (None, "parcel"), ("Bookshelf", "parcel"), ("Tea", "parcel"),
    ],
)
def test_a_product_name_picks_its_drawing(name, kind):
    assert parcel.drawing(name) == kind


def test_every_drawing_exists():
    drawn = set(re.findall(r'<symbol id="(\w+)"', (WEB / "products.svg").read_text()))
    assert {kind for kind, _ in parcel._DRAWINGS} | {"parcel"} == drawn


def test_a_brand_picture_is_found_by_sku_and_the_drawing_stays_behind_it():
    ndr = Ndr(items=[{"name": "Kurta", "qty": 2, "sku": "A/7 b"}, {"name": "Lamp", "qty": 1, "sku": None}])
    first, second = parcel.items(ndr, "https://img.brand.in/p/{sku}.jpg?w=200")
    assert first == {
        "name": "Kurta", "qty": 2, "sku": "A/7 b", "drawing": "kurta", "photo": "https://img.brand.in/p/A%2F7%20b.jpg?w=200",
    }
    assert second["photo"] is None and second["drawing"] == "parcel"
    assert parcel.items(Ndr(item="Pillow"), None)[0]["drawing"] == "pillow"  # stored before items were kept
    assert parcel.items(Ndr(), None) == []


@pytest.mark.parametrize(
    "address",
    [
        "http://img.brand.in/{sku}.jpg", "https://img.brand.in/a.jpg", "https://{sku}.brand.in/a.jpg", "https://img.brand.in/{sku}/{sku}.jpg",
        "https://user:pass@brand.in/{sku}", "https://localhost/{sku}", "https://10.0.0.1/{sku}", "https://brand.in:8443/{sku}",
        "javascript:alert({sku})", 'https://brand.in/{sku}"onload=x', "https://brand.in/{sku} x", "{sku}", "https://[::1/{sku}",
    ],
)
def test_other_picture_addresses_are_refused(address):
    with pytest.raises(ValueError):
        parcel.photo_address(address)


def test_a_good_picture_address_is_kept_and_an_empty_one_means_none():
    assert parcel.photo_address(" https://img.brand.in/p/{sku}.jpg ") == "https://img.brand.in/p/{sku}.jpg"
    assert parcel.photo_address("  ") is None and parcel.photo_address(None) is None


@pytest.mark.parametrize(
    "sent, kept",
    [
        ([{"sku": "S1", "name": " Test  Kurta ", "qty": 2, "cost": 9}], [{"name": "Test Kurta", "qty": 2, "sku": "S1"}]),
        ([{"name": "Lamp", "qty": 0}, {"sku": "S2"}, "x", None], [{"name": "Lamp", "qty": 1, "sku": None}]),
        ([{"sku": "S1", "qty": 1}], None), ([], None), (None, None), ("Kurta", None),
    ],
)
def test_only_what_relay_shows_is_kept_of_an_item(sent, kept):
    assert listed(sent) == kept
