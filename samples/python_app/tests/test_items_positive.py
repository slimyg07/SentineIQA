"""Happy-path behaviour."""
from __future__ import annotations


def test_health_endpoint_reports_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_create_item_returns_201_body_and_location(client):
    response = client.post("/items", json={"name": "Widget", "price": 9.99, "quantity": 5})
    assert response.status_code == 201
    assert response.get_json() == {"id": 1, "name": "Widget", "price": 9.99, "quantity": 5}
    assert response.headers["Location"] == "/items/1"


def test_quantity_defaults_to_zero(client):
    response = client.post("/items", json={"name": "Gadget", "price": 3})
    assert response.get_json()["quantity"] == 0


def test_name_is_trimmed(client):
    response = client.post("/items", json={"name": "  Widget  ", "price": 1})
    assert response.get_json()["name"] == "Widget"


def test_get_returns_the_created_item(client, make_item):
    created = make_item(name="Widget", price=2.5, quantity=7)
    response = client.get(f"/items/{created['id']}")
    assert response.status_code == 200
    assert response.get_json() == created


def test_list_is_empty_initially(client):
    response = client.get("/items")
    assert response.status_code == 200
    assert response.get_json() == {"items": [], "total": 0, "limit": 50, "offset": 0}


def test_list_returns_items_in_creation_order(client, make_item):
    for name in ("alpha", "bravo", "charlie"):
        make_item(name=name)
    body = client.get("/items").get_json()
    assert [i["name"] for i in body["items"]] == ["alpha", "bravo", "charlie"]
    assert body["total"] == 3


def test_pagination_returns_requested_window(client, make_item):
    for n in range(5):
        make_item(name=f"item-{n}")
    body = client.get("/items?limit=2&offset=1").get_json()
    assert [i["name"] for i in body["items"]] == ["item-1", "item-2"]
    assert (body["total"], body["limit"], body["offset"]) == (5, 2, 1)


def test_put_replaces_the_whole_item(client, make_item):
    created = make_item(name="Widget", price=1, quantity=1)
    response = client.put(f"/items/{created['id']}", json={"name": "Widget v2", "price": 4.5})
    assert response.status_code == 200
    assert response.get_json() == {"id": created["id"], "name": "Widget v2", "price": 4.5, "quantity": 0}
    assert client.get(f"/items/{created['id']}").get_json()["name"] == "Widget v2"


def test_delete_removes_the_item(client, make_item):
    created = make_item()
    response = client.delete(f"/items/{created['id']}")
    assert response.status_code == 204
    assert response.data == b""
    assert client.get(f"/items/{created['id']}").status_code == 404


def test_ids_are_not_reused_after_delete(client, make_item):
    first = make_item(name="one")
    client.delete(f"/items/{first['id']}")
    second = make_item(name="two")
    assert second["id"] == first["id"] + 1
