"""Unit tests of the API models a provider reports through."""

import re
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from pragma_sdk.models.api import ProviderResponse
from pragma_sdk.models.enums import ResponseStatus
from pragma_sdk.protocol.frames import CHILDREN_PENDING_WITH_OUTPUTS_MESSAGE
from pragma_sdk.types import EventType


RESPONSE_FIELDS = {
    "event_id": "event-1",
    "event_type": EventType.CREATE,
    "resource_id": "shop::acme/postgres::database::orders",
    "organization_id": "acme",
    "provider_version": "1.2.0",
    "timestamp": datetime(2026, 12, 10, tzinfo=UTC),
}


def test_failure_waiting_for_children_is_refused():
    """A failure that waits for its children is refused."""
    with pytest.raises(ValidationError, match=re.escape("Only a successful response can wait for its children.")):
        ProviderResponse.model_validate({**RESPONSE_FIELDS, "status": ResponseStatus.FAILURE, "children_pending": True})


def test_success_waiting_for_children_with_outputs_is_refused():
    """A success that waits for its children while carrying outputs is refused."""
    with pytest.raises(ValidationError, match=re.escape(CHILDREN_PENDING_WITH_OUTPUTS_MESSAGE)):
        ProviderResponse.model_validate({
            **RESPONSE_FIELDS,
            "status": ResponseStatus.SUCCESS,
            "outputs": {"host": "db"},
            "children_pending": True,
        })


def test_success_waiting_for_children_is_accepted():
    """A success without outputs may wait for its children."""
    response = ProviderResponse.model_validate({
        **RESPONSE_FIELDS,
        "status": ResponseStatus.SUCCESS,
        "children_pending": True,
    })

    assert response.children_pending is True


def test_success_with_outputs_is_accepted():
    """A success carrying outputs without waiting for children is accepted."""
    response = ProviderResponse.model_validate({
        **RESPONSE_FIELDS,
        "status": ResponseStatus.SUCCESS,
        "outputs": {"host": "db"},
    })

    assert response.outputs == {"host": "db"}
