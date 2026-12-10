"""Unit tests of the config class and catalog entry derived from a resource type."""

import re

import pytest

from pragma_sdk.models import Resource
from pragma_sdk.protocol.introspection import ResourceTypeSchema
from pragma_sdk.provider.loading import build_catalog_schema_entry, derive_config_class


def test_resource_class_without_config_class_is_refused():
    """A Resource subclass not declaring its Config class has no config class to derive."""
    gear_class = type("Gear", (Resource,), {"__doc__": "A gear."})
    message = (
        "Resource Gear config field is not a Config subclass. "
        "Declare it as Resource[YourConfig, YourOutputs] with a Config subclass."
    )

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        derive_config_class(gear_class)


def test_catalog_entry_keeps_only_optional_fields_with_value():
    """A catalog entry carries the provider, resource and config schema, plus only the optional fields set."""
    schema = ResourceTypeSchema(
        resource="gear",
        description="A gear.",
        config_schema={"type": "object"},
        field_descriptions={},
        outputs_schema=None,
        output_descriptions={"ratio": "Gear ratio."},
    )

    assert build_catalog_schema_entry(schema, "acme/widgets") == {
        "provider": "acme/widgets",
        "resource": "gear",
        "config_schema": {"type": "object"},
        "description": "A gear.",
        "output_descriptions": {"ratio": "Gear ratio."},
    }
