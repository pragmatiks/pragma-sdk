"""Unit tests of the request builders and answer parsers of an upload straight to storage."""

import re
from datetime import UTC, datetime

import httpx
import pytest

from pragma_sdk.exceptions import UploadError, UploadExpiredError
from pragma_sdk.models import UploadAddress, UploadOutcome
from pragma_sdk.storage_upload import build_unsigned_request, build_upload_request, parse_upload_outcome


SIGNED_URL = "https://storage.test/files/report.pdf?signature=abc"

UPLOAD_REQUEST = httpx.Request("PUT", SIGNED_URL)


def test_precondition_failure_counts_as_stored():
    """A 412 means the bytes were already stored under the address."""
    assert parse_upload_outcome(httpx.Response(412, request=UPLOAD_REQUEST)) == UploadOutcome.ALREADY_STORED


def test_expired_address_is_refused_with_storage_answer():
    """A 400 ``ExpiredToken`` is an expired address, named with storage's code and request id."""
    response = httpx.Response(
        400,
        content="<Error><Code>ExpiredToken</Code></Error>",
        headers={"x-guploader-uploadid": "ABC123"},
        request=UPLOAD_REQUEST,
    )
    message = (
        "The upload address expired before storage received the whole upload "
        "(HTTP 400 ExpiredToken, storage request ABC123)."
    )

    pytest.raises(UploadExpiredError, parse_upload_outcome, response).match(f"^{re.escape(message)}$")


def test_refusal_without_error_code_names_status():
    """A refusal whose body carries no error code is named by its status alone."""
    response = httpx.Response(503, content="Service Unavailable", request=UPLOAD_REQUEST)
    message = "Storage refused the upload (HTTP 503)."

    pytest.raises(UploadError, parse_upload_outcome, response).match(f"^{re.escape(message)}$")


def test_upload_request_sends_signed_headers():
    """The upload ``PUT``s to the address with its signed headers and one ``Content-Length`` of the size."""
    address = UploadAddress(
        url=SIGNED_URL,
        headers={"Content-Type": "application/pdf", "content-length": "99"},
        expires_at=datetime(2026, 12, 11, tzinfo=UTC),
    )

    request = build_upload_request(address, iter([b"report"]), 6)

    assert (request.method, str(request.url)) == ("PUT", SIGNED_URL)
    assert request.headers.multi_items() == [
        ("host", "storage.test"),
        ("content-type", "application/pdf"),
        ("content-length", "6"),
    ]
    assert request.extensions["timeout"] == {"connect": 60.0, "read": 60.0, "write": 60.0, "pool": 60.0}


def test_unsigned_request_drops_signature():
    """The unsigned copy keeps the method and the URL without its query."""
    request = build_unsigned_request(UPLOAD_REQUEST)

    assert (request.method, str(request.url)) == ("PUT", "https://storage.test/files/report.pdf")
