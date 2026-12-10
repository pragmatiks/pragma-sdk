"""Unit tests of the value-free descriptions of validation errors."""

from typing import Annotated

import pytest
from pydantic import AfterValidator, ValidationError, create_model

from pragma_sdk.diagnostics.validation_errors import build_validation_error_details


def refuse_port(port: int) -> int:
    """Refuse every port, naming it in the refusal.

    Args:
        port: The port being validated.

    Raises:
        ValueError: Always, repeating the port.
    """
    raise ValueError(f"Port {port} is taken")


Listener = create_model(
    "Listener",
    ports=(list[Annotated[int, AfterValidator(refuse_port)]], ...),
    name=(str, ...),
)


def test_details_replace_validator_messages():
    """A validator's own message is replaced, while pydantic's value-free message is kept."""
    error_info = pytest.raises(ValidationError, Listener.model_validate, {"ports": [5432]})

    assert build_validation_error_details(error_info.value) == [
        {"type": "value_error", "loc": ["ports", 0], "msg": "Value rejected"},
        {"type": "missing", "loc": ["name"], "msg": "Field required"},
    ]
