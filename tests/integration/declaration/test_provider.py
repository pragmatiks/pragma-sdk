"""Integration tests of the provider an installed distribution declares, from distributions under ``tmp_path``."""

import importlib
import importlib.metadata
import re
from collections.abc import Callable, Mapping

import pytest

from pragma_sdk.declaration.provider import (
    DeclaredProvider,
    ProviderDeclarationError,
    load_declared_provider,
    load_package_catalog_names,
)
from pragma_sdk.provider.discovery import DuplicateResourceTypeError
from pragma_sdk.provider.provider import MissingObserveError


type InstallDistribution = Callable[[str, str | None, Mapping[str, str]], None]

ENTRY_POINTS = "[pragma.provider]\nwidgets = acme_widgets\n"
"""``entry_points.txt`` declaring the ``acme_widgets`` package as the ``widgets`` provider."""

RESOURCE_MODULE = '''"""Resource types of a test provider."""

from pragma_sdk import Config, Field, Outputs, Provider, Resource


provider = Provider()


class PartConfig(Config):
    """Configuration of a part.

    Attributes:
        size: Size of the part.
    """

    size: Field[int]


class PartOutputs(Outputs):
    """Outputs of a part.

    Attributes:
        size: Size of the part.
    """

    size: int


@provider.resource("{resource}")
class {class_name}(Resource[PartConfig, PartOutputs]):
    """A part."""
{body}'''
"""Source of a module registering one resource type, formatted with ``resource``, ``class_name`` and ``body``."""

OBSERVED_BODY = "\n    async def on_observe(self) -> PartOutputs | None:\n        return None\n"
"""Class body defining ``on_observe``."""

COMPUTED_BODY = "\n    computed = True\n"
"""Class body declaring the resource type computed."""

SPUR_GEAR_MODULE = '''"""An undecorated subclass of a registered resource type."""

from acme_widgets.gears import Gear


class SpurGear(Gear):
    """A gear left unregistered."""
'''
"""Source of a module subclassing the gear without registering the subclass."""

VENDOR_IMPORTING_INIT = '"""The acme widgets provider."""\n\nfrom acme_vendor import Sprocket\n'
"""Source of a package ``__init__`` importing a resource type from the ``acme_vendor`` package."""


def build_resource_module(resource: str, class_name: str, body: str) -> str:
    """Build the source of a module registering one resource type.

    Args:
        resource: Resource type name the class registers.
        class_name: Name of the resource class.
        body: Class body after its docstring.

    Returns:
        The module source.
    """
    return RESOURCE_MODULE.format(resource=resource, class_name=class_name, body=body)


def test_declared_provider_loads_resource_types_its_package_defines(install_distribution: InstallDistribution):
    """A provider loads the registered types its package and subpackages define, not imported or undecorated ones."""
    install_distribution(
        "acme-vendor", None, {"acme_vendor/__init__.py": build_resource_module("sprocket", "Sprocket", OBSERVED_BODY)}
    )
    install_distribution(
        "acme-widgets",
        ENTRY_POINTS,
        {
            "acme_widgets/__init__.py": VENDOR_IMPORTING_INIT,
            "acme_widgets/gears.py": build_resource_module("gear", "Gear", OBSERVED_BODY),
            "acme_widgets/spur.py": SPUR_GEAR_MODULE,
            "acme_widgets/storage/__init__.py": "",
            "acme_widgets/storage/bins.py": build_resource_module("bin", "Bin", COMPUTED_BODY),
        },
    )

    declared_provider = load_declared_provider("Acme_Widgets")

    assert declared_provider == DeclaredProvider(
        distribution="acme-widgets",
        short_name="widgets",
        package="acme_widgets",
        distribution_version="1.0.0",
        sdk_version=importlib.metadata.version("pragmatiks-sdk"),
        resource_types={
            "bin": importlib.import_module("acme_widgets.storage.bins").Bin,
            "gear": importlib.import_module("acme_widgets.gears").Gear,
        },
    )


def test_uninstalled_distribution_is_refused():
    """A distribution that is not installed declares no provider."""
    with pytest.raises(ProviderDeclarationError, match=r"^Distribution 'acme-absent' is not installed$"):
        load_declared_provider("acme-absent")


def test_distribution_without_entry_point_is_refused(install_distribution: InstallDistribution):
    """A distribution declaring no ``pragma.provider`` entry point is refused, telling what to declare."""
    install_distribution("acme-widgets", None, {})
    message = (
        "Distribution 'acme-widgets' declares no 'pragma.provider' entry point. "
        """Add [project.entry-points."pragma.provider"] <name> = "<package>" to pyproject.toml."""
    )

    with pytest.raises(ProviderDeclarationError, match=f"^{re.escape(message)}$"):
        load_declared_provider("acme-widgets")


def test_distribution_with_two_entry_points_is_refused(install_distribution: InstallDistribution):
    """A distribution declaring two ``pragma.provider`` entry points is refused, naming both."""
    install_distribution("acme-widgets", "[pragma.provider]\nwidgets = acme_widgets\ngadgets = acme_gadgets\n", {})
    message = (
        "Distribution 'acme-widgets' declares 2 'pragma.provider' entry points (gadgets, widgets). Keep exactly one."
    )

    with pytest.raises(ProviderDeclarationError, match=f"^{re.escape(message)}$"):
        load_declared_provider("acme-widgets")


def test_entry_point_naming_module_is_refused(install_distribution: InstallDistribution):
    """An entry point naming a plain module instead of a package is refused."""
    install_distribution(
        "acme-widgets", ENTRY_POINTS, {"acme_widgets.py": build_resource_module("gear", "Gear", OBSERVED_BODY)}
    )
    message = (
        "Entry point of 'acme-widgets' names module 'acme_widgets', not a package. "
        "Point the entry point at the package holding the @provider.resource() classes."
    )

    with pytest.raises(ProviderDeclarationError, match=f"^{re.escape(message)}$"):
        load_declared_provider("acme-widgets")


def test_package_without_resource_types_is_refused(install_distribution: InstallDistribution):
    """A package defining no resource type is refused."""
    install_distribution("acme-widgets", ENTRY_POINTS, {"acme_widgets/__init__.py": '"""No resource types."""\n'})
    message = (
        "Package 'acme_widgets' declared by 'acme-widgets' defines no resource types. "
        "Point the entry point at the package holding the @provider.resource() classes."
    )

    with pytest.raises(ProviderDeclarationError, match=f"^{re.escape(message)}$"):
        load_declared_provider("acme-widgets")


def test_unobserved_resource_type_of_package_is_raised(install_distribution: InstallDistribution):
    """A non-computed resource type the package defines without ``on_observe`` raises its own refusal."""
    install_distribution(
        "acme-widgets", ENTRY_POINTS, {"acme_widgets/__init__.py": build_resource_module("gear", "Gear", "")}
    )

    with pytest.raises(MissingObserveError) as error_info:
        load_declared_provider("acme-widgets")

    assert (error_info.value.resource, error_info.value.module_name) == ("gear", "acme_widgets")


def test_refused_resource_type_imported_from_outside_is_declaration_error(install_distribution: InstallDistribution):
    """A refused resource type the package imports from another package is a declaration error naming its module."""
    install_distribution(
        "acme-vendor", None, {"acme_vendor/__init__.py": build_resource_module("sprocket", "Sprocket", "")}
    )
    install_distribution("acme-widgets", ENTRY_POINTS, {"acme_widgets/__init__.py": VENDOR_IMPORTING_INIT})
    message = (
        "Resource type 'sprocket' in module 'acme_vendor', which 'acme_widgets' imports from outside the package, "
        "defines no on_observe. Add on_observe to it, or, if it comes from another provider, depend on a version "
        "of that provider built with SDK 14 or later."
    )

    with pytest.raises(ProviderDeclarationError, match=f"^{re.escape(message)}$"):
        load_declared_provider("acme-widgets")


def test_resource_name_registered_twice_is_refused(install_distribution: InstallDistribution):
    """Two classes of the package registering one resource name through two providers are refused."""
    install_distribution(
        "acme-widgets",
        ENTRY_POINTS,
        {
            "acme_widgets/__init__.py": "",
            "acme_widgets/gears.py": build_resource_module("gear", "Gear", OBSERVED_BODY),
            "acme_widgets/spares.py": build_resource_module("gear", "Gear", OBSERVED_BODY),
        },
    )
    message = (
        "Resource type 'gear' is registered by both acme_widgets.gears.Gear and acme_widgets.spares.Gear. "
        "Give each @provider.resource() class its own resource name."
    )

    with pytest.raises(DuplicateResourceTypeError, match=f"^{re.escape(message)}$") as error_info:
        load_declared_provider("acme-widgets")

    assert error_info.value.resource_name == "gear"


def test_package_catalog_names_are_keyed_by_declared_package(install_distribution: InstallDistribution):
    """Each distribution's catalog name is keyed by the package its entry point names."""
    install_distribution("acme-widgets", ENTRY_POINTS, {})
    install_distribution("acme-gadgets", "[pragma.provider]\ngadgets = acme.gadgets\n", {})

    package_catalog_names = load_package_catalog_names({"acme-widgets": "acme/widgets", "acme-gadgets": "acme/gadgets"})

    assert package_catalog_names == {"acme_widgets": "acme/widgets", "acme.gadgets": "acme/gadgets"}


def test_package_declared_under_two_catalog_names_is_refused(install_distribution: InstallDistribution):
    """Two distributions declaring one package under different catalog names are refused."""
    install_distribution("acme-widgets", ENTRY_POINTS, {})
    install_distribution("fork-widgets", "[pragma.provider]\nwidgets = acme_widgets\n", {})
    message = (
        "Distribution 'fork-widgets' declares package 'acme_widgets', which another provider distribution declares "
        "too, under catalog name 'acme/widgets' instead of 'fork/widgets'. Give each provider its own package."
    )

    with pytest.raises(ProviderDeclarationError, match=f"^{re.escape(message)}$"):
        load_package_catalog_names({"acme-widgets": "acme/widgets", "fork-widgets": "fork/widgets"})
