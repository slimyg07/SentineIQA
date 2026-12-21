"""Flask application factory for the inventory API."""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from flask import Flask, Response, jsonify, request, url_for
from werkzeug.exceptions import HTTPException

from inventory_api.errors import ApiError
from inventory_api.store import ItemStore
from inventory_api.validation import validate_item_payload

MAX_BODY_BYTES = 64 * 1024
DEFAULT_LIMIT = 50
MAX_LIMIT = 100
_INT_RE = re.compile(r"-?[0-9]+")  # explicit ASCII digits: \d would accept other scripts

log = logging.getLogger(__name__)


def create_app(store: ItemStore | None = None) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BODY_BYTES
    app.json.sort_keys = False
    items = store if store is not None else ItemStore()

    # ----------------------------- routes -------------------------------- #
    @app.get("/health")
    def health() -> Response:
        return jsonify(status="ok")

    @app.get("/items")
    def list_items() -> Response:
        limit = _int_arg("limit", DEFAULT_LIMIT, minimum=1, maximum=MAX_LIMIT)
        offset = _int_arg("offset", 0, minimum=0)
        page, total = items.list(limit=limit, offset=offset)
        return jsonify(items=[i.to_dict() for i in page], total=total, limit=limit, offset=offset)

    @app.post("/items")
    def create_item() -> Response:
        item = items.create(validate_item_payload(_read_json()))
        response = jsonify(item.to_dict())
        response.status_code = 201
        response.headers["Location"] = url_for("get_item", item_id=item.id)
        return response

    @app.get("/items/<int:item_id>")
    def get_item(item_id: int) -> Response:
        return jsonify(items.get(item_id).to_dict())

    @app.put("/items/<int:item_id>")
    def replace_item(item_id: int) -> Response:
        return jsonify(items.replace(item_id, validate_item_payload(_read_json())).to_dict())

    @app.delete("/items/<int:item_id>")
    def delete_item(item_id: int) -> tuple[str, int]:
        items.delete(item_id)
        return "", 204

    # ------------------------- error handling ---------------------------- #
    @app.errorhandler(ApiError)
    def handle_api_error(exc: ApiError) -> tuple[Response, int]:
        return _error(exc.status, exc.code, exc.message)

    @app.errorhandler(HTTPException)
    def handle_http_error(exc: HTTPException) -> tuple[Response, int]:
        code = (exc.name or "error").lower().replace(" ", "_")
        return _error(exc.code or 500, code, exc.description or exc.name)

    @app.errorhandler(Exception)
    def handle_unexpected(exc: Exception) -> tuple[Response, int]:
        log.exception("Unhandled error")
        return _error(500, "internal_error", "Internal server error")

    return app


def _error(status: int, code: str, message: str) -> tuple[Response, int]:
    return jsonify(error={"code": code, "message": message}), status


def _read_json() -> Any:
    if not request.is_json:
        raise ApiError("Content-Type must be application/json", status=415, code="unsupported_media_type")
    try:
        return json.loads(request.get_data())
    except (ValueError, UnicodeDecodeError):
        raise ApiError("Body is not valid JSON", status=400, code="invalid_json") from None


def _int_arg(name: str, default: int, *, minimum: int, maximum: int | None = None) -> int:
    raw = request.args.get(name)
    if raw is None:
        return default
    if not _INT_RE.fullmatch(raw):
        raise ApiError(f"'{name}' must be an integer", status=400, code="validation_error")
    value = int(raw)
    if value < minimum or (maximum is not None and value > maximum):
        bound = f"at least {minimum}" if maximum is None else f"between {minimum} and {maximum}"
        raise ApiError(f"'{name}' must be {bound}", status=400, code="validation_error")
    return value
