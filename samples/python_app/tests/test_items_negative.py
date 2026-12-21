"""Invalid input and error handling: the API must fail predictably, never with a 500."""
from __future__ import annotations

import pytest

INVALID_PAYLOADS = [
    pytest.param({"price": 1}, "name", id="missing-name"),
    pytest.param({"name": "x"}, "price", id="missing-price"),
    pytest.param({"name": 123, "price": 1}, "name", id="name-not-a-string"),
    pytest.param({"name": "", "price": 1}, "name", id="name-empty"),
    pytest.param({"name": "   ", "price": 1}, "name", id="name-whitespace-only"),
    pytest.param({"name": "x", "price": "9.99"}, "price", id="price-is-a-string"),
    pytest.param({"name": "x", "price": True}, "price", id="price-is-a-bool"),
    pytest.param({"name": "x", "price": None}, "price", id="price-is-null"),
    pytest.param({"name": "x", "price": -0.01}, "price", id="price-negative"),
    pytest.param({"name": "x", "price": 1, "quantity": -1}, "quantity", id="quantity-negative"),
    pytest.param({"name": "x", "price": 1, "quantity": 1.5}, "quantity", id="quantity-float"),
    pytest.param({"name": "x", "price": 1, "quantity": True}, "quantity", id="quantity-bool"),
    pytest.param({"name": "x", "price": 1, "quantity": "3"}, "quantity", id="quantity-string"),
    pytest.param({"name": "x", "price": 1, "colour": "red"}, "colour", id="unknown-field"),
]


@pytest.mark.parametrize(("payload", "field"), INVALID_PAYLOADS)
def test_create_rejects_invalid_payload(client, payload, field):
    response = client.post("/items", json=payload)
    assert response.status_code == 400
    error = response.get_json()["error"]
    assert error["code"] == "validation_error"
    assert field in error["message"]
    assert client.get("/items").get_json()["total"] == 0  # nothing was stored


@pytest.mark.parametrize(("payload", "field"), INVALID_PAYLOADS)
def test_replace_rejects_invalid_payload(client, make_item, payload, field):
    created = make_item(name="original")
    response = client.put(f"/items/{created['id']}", json=payload)
    assert response.status_code == 400
    assert client.get(f"/items/{created['id']}").get_json() == created  # unchanged


def test_non_json_content_type_is_rejected_with_415(client):
    response = client.post("/items", data="name=x&price=1", content_type="application/x-www-form-urlencoded")
    assert response.status_code == 415
    assert response.get_json()["error"]["code"] == "unsupported_media_type"


def test_malformed_json_is_rejected_with_400(client):
    response = client.post("/items", data="{not json", content_type="application/json")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_json"


@pytest.mark.parametrize("body", ["[]", '"text"', "42", "null"])
def test_non_object_json_body_is_rejected(client, body):
    response = client.post("/items", data=body, content_type="application/json")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_body"


@pytest.mark.parametrize("method", ["get", "put", "delete"])
def test_unknown_item_returns_404(client, method):
    kwargs = {"json": {"name": "x", "price": 1}} if method == "put" else {}
    response = getattr(client, method)("/items/999", **kwargs)
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


def test_duplicate_name_is_a_conflict_case_insensitively(client, make_item):
    make_item(name="Widget")
    response = client.post("/items", json={"name": "WIDGET", "price": 1})
    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "conflict"


def test_replace_cannot_steal_another_items_name(client, make_item):
    make_item(name="alpha")
    other = make_item(name="bravo")
    response = client.put(f"/items/{other['id']}", json={"name": "alpha", "price": 1})
    assert response.status_code == 409


def test_unsupported_method_returns_json_405(client):
    response = client.patch("/items/1", json={})
    assert response.status_code == 405
    assert response.get_json()["error"]["code"] == "method_not_allowed"


def test_unknown_route_returns_json_404(client):
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=-1", "limit=101", "limit=abc", "limit=1.5", "limit=", "offset=-1", "offset=x"],
)
def test_invalid_pagination_parameters_return_400(client, query):
    response = client.get(f"/items?{query}")
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "validation_error"
