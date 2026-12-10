"""Unit tests of the declaration decisions that take a provider's entry points and refusals as plain inputs."""

import re
from importlib.metadata import EntryPoint, EntryPoints

import pytest

from pragma_sdk.declaration.provider import (
    ProviderDeclarationError,
    build_outside_resource_message,
    find_declared_entry_point,
    parse_declared_package,
)
from pragma_sdk.protocol.constants import MAXIMUM_OPERATION_DEADLINE_SECONDS
from pragma_sdk.provider.provider import MissingObserveError, MissingOutputsError, OperationDeadlineOutOfRangeError


LOCATION = "Resource type 'sprocket' in module 'acme_vendor', which 'acme_widgets' imports from outside the package,"
"""Start of every message about a refused resource type imported from outside the package."""


@pytest.mark.parametrize(
    ("error", "fix"),
    [
        (
            OperationDeadlineOutOfRangeError("sprocket", "acme_vendor"),
            ' declares an operation_deadline_seconds that is refused: resource "sprocket" declares '
            f"operation_deadline_seconds outside 1 to {MAXIMUM_OPERATION_DEADLINE_SECONDS} seconds. Set it within "
            "that range, or remove it to use the default. If it comes from another provider, depend on a version of "
            "that provider that declares a valid one.",
        ),
        (
            MissingObserveError("sprocket", "acme_vendor"),
            " defines no on_observe. Add on_observe to it, or, if it comes from another provider, depend on a version "
            "of that provider built with SDK 14 or later.",
        ),
        (
            MissingOutputsError("sprocket", "acme_vendor"),
            " declares no Outputs class. Declare one on it, or, if it comes from another provider, depend on a version "
            "of that provider that declares one.",
        ),
    ],
)
def test_outside_resource_message_tells_how_to_fix_refusal(
    error: MissingObserveError | MissingOutputsError | OperationDeadlineOutOfRangeError, fix: str
):
    """The message about an imported refused resource type names it, its module and the fix for its refusal."""
    assert build_outside_resource_message(error, "acme_widgets") == LOCATION + fix


def test_entry_point_without_distribution_is_not_declared():
    """An entry point that belongs to no distribution is not the distribution's entry point."""
    entry_points = EntryPoints([EntryPoint(name="widgets", value="acme_widgets", group="pragma.provider")])
    message = (
        "Distribution 'acme-widgets' declares no 'pragma.provider' entry point. "
        """Add [project.entry-points."pragma.provider"] <name> = "<package>" to pyproject.toml."""
    )

    pytest.raises(ProviderDeclarationError, find_declared_entry_point, "acme-widgets", entry_points).match(
        f"^{re.escape(message)}$"
    )


def test_entry_point_naming_object_is_declaration_error():
    """An entry point naming an object instead of a package is refused, naming the distribution."""
    entry_point = EntryPoint(name="widgets", value="acme_widgets:provider", group="pragma.provider")

    pytest.raises(ProviderDeclarationError, parse_declared_package, "acme-widgets", entry_point).match(
        "^Distribution 'acme-widgets': "
    )
