"""Sample system under test: a small in-memory inventory REST API."""
from inventory_api.app import create_app

__all__ = ["create_app"]
