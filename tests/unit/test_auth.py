"""Unit tests of the bearer token authentication of API requests."""

import re

import httpx
import pytest

from pragma_sdk.auth import BearerAuth


API_URL = "https://api.pragmatiks.test/resources"
"""URL of the authenticated request."""


def test_empty_token_is_refused():
    """An empty token is refused before any request is sent."""
    pytest.raises(ValueError, BearerAuth, "").match(f"^{re.escape('Bearer token cannot be empty')}$")


def test_auth_flow_sends_bearer_token():
    """The flow sends the request once, carrying the token as its bearer ``Authorization``."""
    request = httpx.Request("GET", API_URL)

    sent = list(BearerAuth("token-1").auth_flow(request))

    assert sent == [request]
    assert request.headers["Authorization"] == "Bearer token-1"


async def test_async_auth_flow_sends_bearer_token():
    """The async flow sends the request once, carrying the token as its bearer ``Authorization``."""
    request = httpx.Request("GET", API_URL)

    sent = [sent_request async for sent_request in BearerAuth("token-1").async_auth_flow(request)]

    assert sent == [request]
    assert request.headers["Authorization"] == "Bearer token-1"
