"""Unit tests of the pure request builders and poll decisions of the API clients."""

import re
from datetime import UTC, datetime

import httpx
import pytest

from pragma_sdk.client import (
    build_file_upload_path,
    build_log_follow_request,
    build_log_query,
    build_resource_id,
    compute_deadline,
    decide_deactivation_wait,
    decide_resource_wait,
    is_resource_archived,
    validate_provider_name,
)
from pragma_sdk.exceptions import ResourceDeletedError, ResourceFailedError
from pragma_sdk.types import LifecycleState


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


def test_resource_id_joins_segments():
    """A resource identity joins the project, provider, resource type and name with ``::``."""
    assert build_resource_id("shop", "acme/postgres", "database", "orders") == RESOURCE_ID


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


def test_target_state_ends_wait():
    """A poll reporting the wait's target state ends it, even past the deadline."""
    assert decide_resource_wait(
        RESOURCE_ID, {"lifecycle_state": "ready"}, LifecycleState.READY, timeout=30.0, deadline=130.0, now=200.0
    )
    assert decide_resource_wait(
        RESOURCE_ID, {"lifecycle_state": "deleted"}, LifecycleState.DELETED, timeout=30.0, deadline=130.0, now=200.0
    )
    assert decide_deactivation_wait(RESOURCE_ID, {"lifecycle_state": "draft"}, timeout=30.0, deadline=130.0, now=200.0)


def test_pending_resource_keeps_polling():
    """A poll short of the target keeps the wait polling before the deadline, or forever without one."""
    payload = {"lifecycle_state": "processing"}

    assert not decide_resource_wait(RESOURCE_ID, payload, LifecycleState.READY, timeout=None, deadline=None, now=100.0)
    assert not decide_resource_wait(RESOURCE_ID, payload, LifecycleState.READY, timeout=30.0, deadline=130.0, now=129.0)
    assert not decide_deactivation_wait(
        RESOURCE_ID, {"lifecycle_state": "deactivating"}, timeout=30.0, deadline=130.0, now=129.0
    )


def test_expired_wait_raises_timeout():
    """A poll short of the target at or past the deadline raises, naming the target and the budget."""
    payload = {"lifecycle_state": "deleting"}
    message = f"Resource {RESOURCE_ID} did not reach DELETED within 30.0s"

    with pytest.raises(TimeoutError, match=f"^{re.escape(message)}$"):
        decide_resource_wait(RESOURCE_ID, payload, LifecycleState.DELETED, timeout=30.0, deadline=130.0, now=130.0)

    with pytest.raises(TimeoutError, match=f"^{re.escape(message)}$"):
        decide_resource_wait(RESOURCE_ID, payload, LifecycleState.DELETED, timeout=30.0, deadline=130.0, now=131.0)


def test_failed_resource_ends_wait():
    """A FAILED poll raises, carrying the resource's error and record."""
    payload = {"lifecycle_state": "failed", "error": "Disk quota exceeded"}
    message = f"Resource {RESOURCE_ID} failed: Disk quota exceeded"

    with pytest.raises(ResourceFailedError, match=f"^{re.escape(message)}$") as error_info:
        decide_resource_wait(RESOURCE_ID, payload, LifecycleState.READY, timeout=30.0, deadline=None, now=100.0)

    assert error_info.value.resource_data == payload


def test_deleted_resource_ends_deactivation_wait():
    """A DELETED poll raises during a deactivation wait, carrying the resource's record."""
    payload = {"lifecycle_state": "deleted"}
    message = f"Resource {RESOURCE_ID} was deleted while it was being deactivated."

    with pytest.raises(ResourceDeletedError, match=f"^{re.escape(message)}$") as error_info:
        decide_deactivation_wait(RESOURCE_ID, payload, timeout=30.0, deadline=None, now=100.0)

    assert error_info.value.resource_data == payload


def test_not_found_after_observation_means_archived():
    """Only a 404 after a successful poll means the resource was archived."""
    assert is_resource_archived(httpx.codes.NOT_FOUND, True)
    assert not is_resource_archived(httpx.codes.NOT_FOUND, False)
    assert not is_resource_archived(httpx.codes.INTERNAL_SERVER_ERROR, True)
