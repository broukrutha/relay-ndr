"""Photos of products: the brand's own; a labelled sample on a test order; else none."""

from pathlib import Path

import pytest

from relay.db.models import Ndr
from relay.ingestion.poller import listed
from relay.ops import parcel
from relay.simulators.faketms import synthetic

GOODS = Path(parcel.__file__).resolve().parents[1] / "web" / "goods"


@pytest.mark.parametrize(
    "name, kind",
    [
        ("Kurta", "kurta"), ("Test Kurta", "kurta"), ("Cotton bedsheet, double", "bedsheet"), ("Running shoes, size 8", "shoes"),
        ("Copper water bottle, 900 ml", "bottle"), ("Cotton T-shirt", "tshirt"), ("Test T-shirt", "tshirt"), ("Face wash", "facewash"),
        ("Test Face Wash", "facewash"), ("Wireless earbuds", "earbuds"), ("Trimmer", "trimmer"), ("Pillow", "pillow"),
        ("Lipstick", "lipstick"), ("Pillow covers", None), ("Shoebox", None), ("Dress shirt", None), ("", None), (None, None),
    ],
)
def test_a_product_name_picks_its_sample_photo(name, kind):
    assert parcel.sample_photo(name) == (kind and f"/assets/goods/{kind}.webp")


def test_every_sample_photo_exists_and_is_credited():
    credits = (GOODS / "CREDITS.txt").read_text()
    assert {p.stem for p in GOODS.glob("*.webp")} == set(parcel._SAMPLES)
    assert all(f"{kind}.webp" in credits for kind in parcel._SAMPLES)


def test_every_product_of_the_local_simulator_has_a_photo():
    assert all(parcel.sample_photo(name) for name in synthetic.ITEMS)


def test_a_brand_photo_is_found_by_sku():
    ndr = Ndr(items=[{"name": "Kurta", "qty": 2, "sku": "A/7 b"}, {"name": "Lamp", "qty": 1, "sku": None}])
    first, second = parcel.items(ndr, "https://img.brand.in/p/{sku}.jpg?w=200", demo=True)
    assert first == {
        "name": "Kurta", "qty": 2, "sku": "A/7 b", "photo": "https://img.brand.in/p/A%2F7%20b.jpg?w=200", "sample": False,
    }
    assert (second["photo"], second["sample"]) == (None, False)
    assert parcel.items(Ndr(), None) == []


def test_a_sample_photo_never_stands_on_a_real_order():
    ndr = Ndr(item="Kurta")  # stored before items were kept
    assert (parcel.items(ndr, None)[0]["photo"], parcel.items(ndr, None)[0]["sample"]) == (None, False)
    shown = parcel.items(ndr, None, demo=True)[0]
    assert (shown["photo"], shown["sample"]) == ("/assets/goods/kurta.webp", True)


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
