"""Unit tests of the address declared bytes are uploaded to."""

import re
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from pragma_sdk.models.upload import UploadAddress


SIGNED_URL = "https://storage.test/wheels/acme.whl?signature=abc"

EXPIRES_AT = datetime(2026, 12, 11, tzinfo=UTC)


def test_unparseable_address_is_refused_without_repeating_it():
    """An address httpx cannot parse is refused by a message that leaves the address out."""
    error_info = pytest.raises(ValidationError, UploadAddress, url="https://[::1", headers={}, expires_at=EXPIRES_AT)

    error_info.match(re.escape("The upload address must be an http or https URL with a host"))
    assert "[::1" not in str(error_info.value)


def test_unsendable_header_is_refused_by_name():
    """A header value httpx cannot send is refused, naming the header but not its value."""
    error_info = pytest.raises(
        ValidationError, UploadAddress, url=SIGNED_URL, headers={"X-Meta": "line\nbreak"}, expires_at=EXPIRES_AT
    )

    error_info.match(re.escape("The upload header 'X-Meta' cannot be sent in an HTTP request"))
    assert "line" not in str(error_info.value)
