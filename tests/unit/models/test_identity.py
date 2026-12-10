"""Unit tests of the structured identity of a platform resource."""

import re
from typing import Any

import pytest

from pragma_sdk.models.identity import InvalidResourceIdentityError, ResourceIdentity, validate_segment


NOT_TEXT: Any = 42


@pytest.mark.parametrize(
    ("value", "message"),
    [
        pytest.param(42, "name must be a string, got int", id="not-text"),
        pytest.param(" ", "name must be a non-empty string", id="blank"),
        pytest.param("orders::eu", "name must not contain the reserved separator '::': 'orders::eu'", id="separator"),
        pytest.param("orders\neu", "name must not contain control characters: 'orders\\neu'", id="control-character"),
    ],
)
def test_invalid_segment_is_refused(value: Any, message: str):
    """A segment that is not text, blank, or carries the separator or a control character is refused."""
    pytest.raises(InvalidResourceIdentityError, validate_segment, value, "name").match(f"^{re.escape(message)}$")


def test_parsing_non_text_is_refused():
    """Parsing a value that is not text is refused."""
    message = "ResourceIdentity.parse expects a string, got int"

    pytest.raises(InvalidResourceIdentityError, ResourceIdentity.parse, NOT_TEXT).match(f"^{re.escape(message)}$")


def test_parsing_three_segments_is_refused():
    """Parsing a canonical string without exactly four segments is refused."""
    message = "ResourceIdentity.parse expects exactly 4 '::'-delimited segments, got 3: 'shop::acme/postgres::orders'"

    pytest.raises(InvalidResourceIdentityError, ResourceIdentity.parse, "shop::acme/postgres::orders").match(
        f"^{re.escape(message)}$"
    )


def test_parsed_identity_renders_canonical_string():
    """A parsed identity renders back to the canonical string it was parsed from."""
    identity = ResourceIdentity.parse("shop::acme/postgres::database::orders")

    assert identity.resource == "database"
    assert str(identity) == "shop::acme/postgres::database::orders"


def test_equal_identities_hash_alike():
    """Identities with the same segments collapse to one member of a set."""
    parsed = ResourceIdentity.parse("shop::acme/postgres::database::orders")
    built = ResourceIdentity(project_id="shop", provider="acme/postgres", resource="database", name="orders")

    assert len({parsed, built}) == 1
