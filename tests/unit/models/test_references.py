"""Unit tests of the config references a resource declares on other resources."""

import re

import pytest

from pragma_sdk.exceptions import UnresolvedReferenceError
from pragma_sdk.models.base import Resource
from pragma_sdk.models.references import Dependency, FieldReference, require_resolved


def test_unresolved_reference_is_refused_by_identity():
    """A field reference is refused, naming its field and resource but no value."""
    reference = FieldReference(
        project_id="shop", provider="acme/postgres", resource="database", name="orders", field="url"
    )
    message = (
        "Field 'url' of resource acme/postgres/database/orders is an unresolved reference. Read resolved config "
        "values only in on_create, on_update or on_delete, never in a child's config returned by read()."
    )

    pytest.raises(UnresolvedReferenceError, require_resolved, reference).match(f"^{re.escape(message)}$")


def test_resolved_value_passes_through():
    """A value that is not a field reference is returned as it is."""
    assert require_resolved(5432) == 5432


async def test_unresolved_dependency_is_refused():
    """A dependency the runtime has not resolved refuses to resolve, naming its identity."""
    dependency = Dependency[Resource](project_id="shop", provider="acme/postgres", resource="database", name="orders")
    message = (
        "Dependency 'shop::acme/postgres::database::orders' not resolved. The dependent resource may not be READY yet."
    )

    with pytest.raises(RuntimeError, match=f"^{re.escape(message)}$"):
        await dependency.resolve()


async def test_resolved_dependency_returns_its_resource(orders_database: Resource):
    """A dependency resolves to the resource instance the runtime set."""
    dependency = Dependency[Resource](project_id="shop", provider="acme/postgres", resource="database", name="orders")

    dependency.set_resolved(orders_database)

    assert await dependency.resolve() is orders_database
