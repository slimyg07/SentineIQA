"""Boundaries and unusual-but-legal input."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from inventory_api.models import ItemData
from inventory_api.store import ItemStore
from inventory_api.validation import MAX_NAME_LENGTH, MAX_PRICE, MAX_QUANTITY


def _create(client, **fields):
    return client.post("/items", json={"name": "x", "price": 1, **fields})


def test_name_at_the_maximum_length_is_accepted(client):
    assert _create(client, name="a" * MAX_NAME_LENGTH).status_code == 201


def test_name_one_over_the_maximum_is_rejected(client):
    assert _create(client, name="a" * (MAX_NAME_LENGTH + 1)).status_code == 400


def test_length_limit_applies_after_trimming(client):
    padded = " " + "a" * MAX_NAME_LENGTH + " "
    response = _create(client, name=padded)
    assert response.status_code == 201
    assert len(response.get_json()["name"]) == MAX_NAME_LENGTH


def test_unicode_name_round_trips(client):
    name = "Ünïcödé 日本語 🚀"
    created = _create(client, name=name).get_json()
    assert client.get(f"/items/{created['id']}").get_json()["name"] == name


@pytest.mark.parametrize("price", [0, 0.0, MAX_PRICE])
def test_price_boundaries_are_accepted(client, price):
    assert _create(client, price=price).status_code == 201


def test_price_above_the_maximum_is_rejected(client):
    assert _create(client, price=MAX_PRICE + 0.01).status_code == 400


def test_price_is_rounded_to_two_decimals(client):
    assert _create(client, price=19.999).get_json()["price"] == 20.0


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_price_literals_are_rejected(client, literal):
    # Python's json module accepts these tokens although strict JSON does not.
    body = f'{{"name": "x", "price": {literal}}}'
    response = client.post("/items", data=body, content_type="application/json")
    assert response.status_code == 400


@pytest.mark.parametrize("quantity", [0, MAX_QUANTITY])
def test_quantity_boundaries_are_accepted(client, quantity):
    assert _create(client, quantity=quantity).status_code == 201


def test_quantity_above_the_maximum_is_rejected(client):
    assert _create(client, quantity=MAX_QUANTITY + 1).status_code == 400


@pytest.mark.parametrize("limit", [1, 100])
def test_limit_boundaries_are_accepted(client, limit):
    assert client.get(f"/items?limit={limit}").status_code == 200


def test_offset_past_the_end_returns_empty_page_but_true_total(client, make_item):
    make_item(name="only")
    body = client.get("/items?offset=50").get_json()
    assert body["items"] == []
    assert body["total"] == 1


def test_put_may_keep_the_items_own_name(client, make_item):
    created = make_item(name="Widget")
    response = client.put(f"/items/{created['id']}", json={"name": "widget", "price": 2})
    assert response.status_code == 200


def test_oversized_body_is_rejected_with_413(client):
    response = client.post("/items", data=b"x" * (128 * 1024), content_type="application/json")
    assert response.status_code == 413


def test_astronomically_large_id_is_just_not_found(client):
    assert client.get("/items/99999999999999999999").status_code == 404


def test_zero_and_negative_ids_are_not_found(client):
    assert client.get("/items/0").status_code == 404
    assert client.get("/items/-1").status_code == 404


def test_store_assigns_unique_ids_under_concurrency():
    store = ItemStore()

    def worker(n: int) -> int:
        return store.create(ItemData(name=f"item-{n}", price=1.0, quantity=1)).id

    with ThreadPoolExecutor(max_workers=16) as pool:
        ids = list(pool.map(worker, range(200)))

    assert len(set(ids)) == 200
    assert store.list(limit=1, offset=0)[1] == 200
