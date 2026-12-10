"""Unit tests of the pure request builders and poll decisions of the API clients."""

import re
from datetime import UTC, datetime

import httpx
import pytest

from pragma_sdk.client import (
    build_file_upload_path,
    build_log_follow_request,
    build_log_query,
    compute_deadline,
    raise_if_resource_deleted,
    raise_if_resource_failed,
    validate_provider_name,
)
from pragma_sdk.exceptions import ResourceDeletedError, ResourceFailedError


RESOURCE_ID = "shop::acme/postgres::database::orders"


@pytest.mark.parametrize(
    "provider_name", [pytest.param("postgres", id="no-namespace"), pytest.param("acme/", id="empty-name")]
)
def test_unnamespaced_provider_is_refused(provider_name: str):
    """A provider name that is not ``org/name`` is refused."""
    message = f"Provider name must be namespaced as 'org/name', got: {provider_name!r}"

    pytest.raises(ValueError, validate_provider_name, provider_name).match(f"^{re.escape(message)}$")


def test_namespaced_provider_is_kept():
    """An ``org/name`` provider name is returned unchanged."""
    assert validate_provider_name("acme/postgres") == "acme/postgres"


def test_file_upload_path_encodes_segments():
    """The upload path encodes the project and the file name, slashes included."""
    assert build_file_upload_path("shop eu", "reports/q4.pdf") == "/projects/shop%20eu/files/reports%2Fq4.pdf/upload"


def test_log_query_without_since_omits_it():
    """A log query without ``since`` carries the resource and the tail only."""
    assert build_log_query("acme/postgres", "database", "orders", None, 50) == {
        "provider": "acme/postgres",
        "resource": "database",
        "name": "orders",
        "tail": 50,
    }


def test_naive_since_is_refused():
    """A ``since`` without a timezone is refused."""
    message = "since must be a timezone-aware datetime."

    pytest.raises(ValueError, build_log_query, "acme/postgres", "database", "orders", datetime(2026, 12, 10), 50).match(
        f"^{re.escape(message)}$"
    )


def test_follow_request_streams_logs_since_timestamp():
    """A follow request streams the project's logs from ``since``, with a long read timeout."""
    since = datetime(2026, 12, 10, 9, 30, tzinfo=UTC)

    assert build_log_follow_request("shop", "acme/postgres", "database", "orders", since, 50, 10.0) == {
        "method": "GET",
        "url": "/projects/shop/resources/logs",
        "params": {
            "provider": "acme/postgres",
            "resource": "database",
            "name": "orders",
            "tail": 50,
            "since": "2026-12-10T09:30:00+00:00",
            "follow": "true",
        },
        "timeout": httpx.Timeout(10.0, read=60.0),
    }


def test_deadline_follows_budget():
    """A budget becomes a deadline on the caller's clock, while ``0`` or ``None`` waits forever."""
    assert compute_deadline(30.0, 100.0) == 130.0
    assert compute_deadline(0, 100.0) is None
    assert compute_deadline(None, 100.0) is None


def test_failed_resource_is_raised():
    """A FAILED payload raises, carrying the resource's error and record."""
    payload = {"lifecycle_state": "failed", "error": "Disk quota exceeded"}
    message = f"Resource {RESOURCE_ID} failed: Disk quota exceeded"

    error_info = pytest.raises(ResourceFailedError, raise_if_resource_failed, RESOURCE_ID, payload)

    error_info.match(f"^{re.escape(message)}$")
    assert error_info.value.resource_data == payload


def test_deleted_resource_is_raised():
    """A DELETED payload raises, carrying the resource's record."""
    payload = {"lifecycle_state": "deleted"}

    error_info = pytest.raises(ResourceDeletedError, raise_if_resource_deleted, RESOURCE_ID, payload)

    assert error_info.value.resource_data == payload


def test_ready_resource_passes_checks():
    """A READY payload is neither failed nor deleted."""
    payload = {"lifecycle_state": "ready"}

    assert raise_if_resource_failed(RESOURCE_ID, payload) is None
    assert raise_if_resource_deleted(RESOURCE_ID, payload) is None
