"""Unit tests of the JSON encoding of provider models with secret values revealed."""

from pydantic import BaseModel, SecretStr, create_model

from pragma_sdk.provider.revealed_json import build_revealed_json


DatabaseCredentials = create_model(
    "DatabaseCredentials", __base__=BaseModel, user=(str, ...), password=(SecretStr, ...)
)


def test_model_secrets_are_revealed():
    """A model's secret values are written as the values they hold."""
    credentials = DatabaseCredentials.model_validate({"user": "orders", "password": "opensesame"})

    assert build_revealed_json({"primary": credentials}) == {"primary": {"user": "orders", "password": "opensesame"}}
