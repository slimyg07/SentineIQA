"""INTENTIONALLY BROKEN tests: realistic input for SentinelQA's parser and (later) classifier.

Not part of the default test run. Execute explicitly:
    pytest samples/python_app/demo_failures
Expected outcome is listed in the EXPECTED comment below.
"""
from __future__ import annotations

import sys

import pytest

from inventory_api import create_app

# EXPECTED: passed=1  failed=3  error=1  skipped=3 (incl. 1 xfail)


@pytest.fixture
def client():
    return create_app().test_client()


@pytest.fixture
def broken_database():
    raise RuntimeError("database unavailable: connection refused to db.internal:5432")


def _average(values: list[float]) -> float:
    return sum(values) / len(values)


def test_baseline_passes(client):
    assert client.get("/health").status_code == 200


def test_assertion_failure_wrong_status_code(client):
    response = client.post("/items", json={"name": "Widget", "price": 1})
    assert response.status_code == 200  # intentionally wrong: the API returns 201


def test_unhandled_exception_in_helper():
    assert _average([]) == 0  # ZeroDivisionError


def test_setup_error_from_broken_fixture(broken_database):
    pytest.fail("never reached")


def test_failure_with_captured_output():
    print("checkout started for order 42")
    print("payment gateway timeout after 30s", file=sys.stderr)
    assert False, "order 42 was not confirmed"


@pytest.mark.skip(reason="feature flag 'bulk-import' is disabled")
def test_skipped_by_marker():
    raise AssertionError("must not run")


def test_skipped_at_runtime():
    pytest.skip("requires GPU runner")


@pytest.mark.xfail(reason="known bug #123: float rounding", strict=False)
def test_expected_failure():
    assert round(2.675, 2) == 2.68
