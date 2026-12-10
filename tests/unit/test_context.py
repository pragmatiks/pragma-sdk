"""Unit tests of the refusals of callbacks and defining providers outside what the runtime binds."""

import re

import pytest

from pragma_sdk.context import compute_defining_provider, package_catalog_names_scope, require_runtime_context


BUCKET_CLASS = type("Bucket", (), {"__module__": "acme_provider.gcp.storage"})
"""Resource class defined in the package ``acme_provider.gcp``."""


def test_callback_outside_lifecycle_method_is_refused():
    """A callback made with no runtime context bound is refused, naming the callback."""
    message = (
        "apply_resource is available only in on_create, on_update and on_delete, while the Pragmatiks runtime runs them"
    )

    pytest.raises(RuntimeError, require_runtime_context, "apply_resource").match(f"^{re.escape(message)}$")


def test_defining_provider_unbound_is_refused():
    """With no package catalog names bound, the defining provider of a class is refused."""
    message = (
        "The provider of Bucket is known only inside a lifecycle method the Pragmatiks runtime or the "
        "ProviderHarness runs. Read it from such a lifecycle method."
    )

    pytest.raises(RuntimeError, compute_defining_provider, BUCKET_CLASS).match(f"^{re.escape(message)}$")


def test_resource_class_outside_bound_packages_is_refused():
    """A class is refused, naming its module, where the only bound package merely prefixes that module's name."""
    message = (
        "Bucket is defined in module 'acme_provider.gcp.storage', which belongs neither to the provider nor to a "
        "provider it embeds. Depend on the provider defining it, so that provider is declared under pragma.embeds, "
        "then publish again."
    )

    with package_catalog_names_scope({"acme": "acme/base"}):
        pytest.raises(RuntimeError, compute_defining_provider, BUCKET_CLASS).match(f"^{re.escape(message)}$")
