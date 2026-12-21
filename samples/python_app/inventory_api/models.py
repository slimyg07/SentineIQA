from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ItemData:
    """Validated client input (no id yet)."""

    name: str
    price: float
    quantity: int = 0


@dataclass(frozen=True, slots=True)
class Item:
    id: int
    name: str
    price: float
    quantity: int

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "name": self.name, "price": self.price, "quantity": self.quantity}
