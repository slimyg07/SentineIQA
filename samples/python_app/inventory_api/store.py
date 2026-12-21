"""Thread-safe in-memory store. Ids are never reused after deletion."""
from __future__ import annotations

import threading

from inventory_api.errors import ConflictError, NotFoundError
from inventory_api.models import Item, ItemData


class ItemStore:
    def __init__(self) -> None:
        self._items: dict[int, Item] = {}
        self._next_id = 1
        self._lock = threading.Lock()

    def create(self, data: ItemData) -> Item:
        with self._lock:
            self._ensure_unique_name(data.name)
            item = Item(self._next_id, data.name, data.price, data.quantity)
            self._items[item.id] = item
            self._next_id += 1
            return item

    def get(self, item_id: int) -> Item:
        with self._lock:
            return self._get_locked(item_id)

    def list(self, *, limit: int, offset: int) -> tuple[list[Item], int]:
        with self._lock:
            items = list(self._items.values())
        return items[offset : offset + limit], len(items)

    def replace(self, item_id: int, data: ItemData) -> Item:
        with self._lock:
            self._get_locked(item_id)
            self._ensure_unique_name(data.name, ignore_id=item_id)
            item = Item(item_id, data.name, data.price, data.quantity)
            self._items[item_id] = item
            return item

    def delete(self, item_id: int) -> None:
        with self._lock:
            self._get_locked(item_id)
            del self._items[item_id]

    # -- helpers (caller must hold the lock) -------------------------------- #
    def _get_locked(self, item_id: int) -> Item:
        try:
            return self._items[item_id]
        except KeyError:
            raise NotFoundError(f"Item {item_id} not found") from None

    def _ensure_unique_name(self, name: str, ignore_id: int | None = None) -> None:
        wanted = name.casefold()
        for item in self._items.values():
            if item.id != ignore_id and item.name.casefold() == wanted:
                raise ConflictError(f"An item named '{item.name}' already exists")
