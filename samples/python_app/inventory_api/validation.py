"""Input validation. Pure functions, no Flask dependency."""
from __future__ import annotations

import math
from typing import Any

from inventory_api.errors import ValidationError
from inventory_api.models import ItemData

MAX_NAME_LENGTH = 100
MAX_PRICE = 1_000_000
MAX_QUANTITY = 1_000_000
_ALLOWED_FIELDS = frozenset({"name", "price", "quantity"})


def validate_item_payload(payload: Any) -> ItemData:
    """Validate a create/replace body. Raises ValidationError with a field-specific message."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object", code="invalid_body")

    unknown = sorted(set(payload) - _ALLOWED_FIELDS)
    if unknown:
        raise ValidationError(f"Unknown field(s): {', '.join(unknown)}")

    return ItemData(
        name=_validate_name(payload),
        price=_validate_price(payload),
        quantity=_validate_quantity(payload),
    )


def _validate_name(payload: dict[str, Any]) -> str:
    if "name" not in payload:
        raise ValidationError("'name' is required")
    name = payload["name"]
    if not isinstance(name, str):
        raise ValidationError("'name' must be a string")
    name = name.strip()
    if not name:
        raise ValidationError("'name' must not be empty")
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError(f"'name' must be at most {MAX_NAME_LENGTH} characters")
    return name


def _validate_price(payload: dict[str, Any]) -> float:
    if "price" not in payload:
        raise ValidationError("'price' is required")
    price = payload["price"]
    # bool is a subclass of int in Python, so it must be excluded explicitly.
    if isinstance(price, bool) or not isinstance(price, (int, float)):
        raise ValidationError("'price' must be a number")
    if not math.isfinite(price):
        raise ValidationError("'price' must be a finite number")
    if not 0 <= price <= MAX_PRICE:
        raise ValidationError(f"'price' must be between 0 and {MAX_PRICE}")
    return round(float(price), 2)


def _validate_quantity(payload: dict[str, Any]) -> int:
    quantity = payload.get("quantity", 0)
    if isinstance(quantity, bool) or not isinstance(quantity, int):
        raise ValidationError("'quantity' must be an integer")
    if not 0 <= quantity <= MAX_QUANTITY:
        raise ValidationError(f"'quantity' must be between 0 and {MAX_QUANTITY}")
    return quantity
