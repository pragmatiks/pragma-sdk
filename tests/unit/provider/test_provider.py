"""Unit tests of the provider grouping resource classes and of the checks it refuses them by."""

import re
from typing import cast

import pytest

from pragma_sdk.models import Config, Field, Outputs, Resource
from pragma_sdk.provider.provider import (
    MissingObserveError,
    MissingOutputsError,
    OperationDeadlineFieldError,
    OperationDeadlineOutOfRangeError,
    Provider,
    is_operation_deadline_in_range,
)


GearConfig = type(
    "GearConfig",
    (Config,),
    {
        "__doc__": "Configuration of a gear.\n\nAttributes:\n    teeth: Number of teeth.",
        "__annotations__": {"teeth": Field[int]},
    },
)

GearOutputs = type(
    "GearOutputs",
    (Outputs,),
    {
        "__doc__": "Outputs of a gear.\n\nAttributes:\n    ratio: Gear ratio.",
        "__annotations__": {"ratio": float},
    },
)


async def observe_gear(gear: Resource) -> None:
    """Report no external gear.

    Args:
        gear: The gear.
    """


def test_registered_resource_class_carries_its_name():
    """A registered class is returned named after its resource type, and the provider lists it."""
    gear_class = type("Gear", (Resource[GearConfig, GearOutputs],), {"__doc__": "A gear.", "on_observe": observe_gear})
    provider = Provider()

    registered = provider.resource("gear")(gear_class)

    assert (registered, registered.resource, provider.resources, repr(provider)) == (
        gear_class,
        "gear",
        {"gear": gear_class},
        "Provider(resources=['gear'])",
    )


def test_object_other_than_resource_class_is_refused():
    """Only a Resource subclass can be registered."""
    message = "@resource() can only decorate Resource subclasses, got <class 'str'>"

    with pytest.raises(TypeError, match=f"^{re.escape(message)}$"):
        Provider().resource("gear")(cast("type[Resource]", str))


def test_computed_declared_as_field_is_refused():
    """A class annotating ``computed`` as a field is refused, telling how to declare it."""
    with pytest.warns(UserWarning, match="shadows an attribute"):
        gear_class = type(
            "Gear",
            (Resource[GearConfig, GearOutputs],),
            {"__doc__": "A gear.", "__annotations__": {"computed": bool}, "computed": True},
        )
    message = 'resource "gear" declares computed as a field; write a bare `computed = True` without a type annotation.'

    with pytest.raises(TypeError, match=f"^{re.escape(message)}$"):
        Provider().resource("gear")(gear_class)


def test_deadline_declared_as_field_is_refused():
    """A class annotating ``operation_deadline_seconds`` as a field is refused, telling how to declare it."""
    with pytest.warns(UserWarning, match="shadows an attribute"):
        gear_class = type(
            "Gear",
            (Resource[GearConfig, GearOutputs],),
            {
                "__doc__": "A gear.",
                "__annotations__": {"operation_deadline_seconds": int},
                "operation_deadline_seconds": 60,
                "on_observe": observe_gear,
            },
        )
    message = (
        'resource "gear" declares operation_deadline_seconds as a field; '
        "write a bare `operation_deadline_seconds = <seconds>` without a type annotation."
    )

    with pytest.raises(OperationDeadlineFieldError, match=f"^{re.escape(message)}$"):
        Provider().resource("gear")(gear_class)


def test_deadline_out_of_range_is_refused():
    """A class declaring an ``operation_deadline_seconds`` out of range is refused, naming its type and module."""
    gear_class = type(
        "Gear",
        (Resource[GearConfig, GearOutputs],),
        {"__doc__": "A gear.", "__module__": "acme_widgets.gears", "operation_deadline_seconds": 0},
    )

    with pytest.raises(OperationDeadlineOutOfRangeError) as error_info:
        Provider().resource("gear")(gear_class)

    assert (type(error_info.value), error_info.value.resource, error_info.value.module_name) == (
        OperationDeadlineOutOfRangeError,
        "gear",
        "acme_widgets.gears",
    )


def test_unobserved_resource_class_is_refused():
    """A non-computed class defining no ``on_observe`` is refused."""
    gear_class = type(
        "Gear", (Resource[GearConfig, GearOutputs],), {"__doc__": "A gear.", "__module__": "acme_widgets.gears"}
    )

    with pytest.raises(MissingObserveError) as error_info:
        Provider().resource("gear")(gear_class)

    assert (error_info.value.resource, error_info.value.module_name) == ("gear", "acme_widgets.gears")


def test_resource_class_without_outputs_is_refused():
    """A non-computed class whose outputs field declares no Outputs class is refused."""
    gear_class = type(
        "Gear",
        (Resource[GearConfig, GearOutputs],),
        {
            "__doc__": "A gear.",
            "__module__": "acme_widgets.gears",
            "__annotations__": {"outputs": None},
            "outputs": None,
            "on_observe": observe_gear,
        },
    )

    with pytest.raises(MissingOutputsError) as error_info:
        Provider().resource("gear")(gear_class)

    assert (error_info.value.resource, error_info.value.module_name) == ("gear", "acme_widgets.gears")


def test_resource_name_registered_twice_is_refused():
    """A second class registering a resource name the provider already holds is refused, naming both."""
    provider = Provider()
    provider.resource("gear")(
        type("Gear", (Resource[GearConfig, GearOutputs],), {"__doc__": "A gear.", "on_observe": observe_gear})
    )
    spare_gear_class = type(
        "SpareGear", (Resource[GearConfig, GearOutputs],), {"__doc__": "A spare gear.", "on_observe": observe_gear}
    )
    message = "Resource 'gear' already registered (existing: Gear, new: SpareGear)"

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        provider.resource("gear")(spare_gear_class)


def test_deadline_in_range_is_none_or_whole_seconds_up_to_maximum():
    """An operation deadline is accepted when it is None or an int from 1 to the maximum, never a bool."""
    values = [None, True, 60.0, "60", 0, 1, 3600, 3601]

    assert [is_operation_deadline_in_range(value) for value in values] == [
        True,
        False,
        False,
        False,
        False,
        True,
        True,
        False,
    ]
