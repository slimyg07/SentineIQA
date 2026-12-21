from __future__ import annotations

from typing import Any, Callable

import pytest
from flask.testing import FlaskClient

from inventory_api import create_app


@pytest.fixture
def client() -> FlaskClient:
    """A client bound to a brand-new app and empty store, so tests never share state."""
    app = create_app()
    app.testing = True
    return app.test_client()


@pytest.fixture
def make_item(client: FlaskClient) -> Callable[..., dict[str, Any]]:
    """Create an item through the API and return its JSON body."""

    def _make(name: str = "Widget", price: float = 1.0, quantity: int = 1) -> dict[str, Any]:
        response = client.post("/items", json={"name": name, "price": price, "quantity": quantity})
        assert response.status_code == 201, response.get_json()
        return response.get_json()

    return _make
