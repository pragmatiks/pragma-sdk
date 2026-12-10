"""Fixtures of the introspection unit tests: a provider whose resource types implement every capability or none."""

from typing import Any

import pytest

from pragma_sdk.declaration.provider import DeclaredProvider
from pragma_sdk.models import Config, ImmutableField, Outputs, Resource
from pragma_sdk.types import Vitals


GearConfig = type(
    "GearConfig",
    (Config,),
    {
        "__doc__": "Configuration of a gear.\n\nAttributes:\n    teeth: Number of teeth.",
        "__annotations__": {"teeth": ImmutableField[int]},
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


async def observe_gear(gear: Any) -> None:
    """Report no external gear.

    Args:
        gear: The gear.
    """


async def list_gear_logs(gear: Any, since: Any = None, tail: int = 100) -> Any:
    """Yield no log entry.

    Args:
        gear: The gear.
        since: Ignored.
        tail: Ignored.

    Yields:
        Nothing.
    """
    for entry in ():
        yield entry


async def follow_gear_logs(gear: Any, since: Any = None, tail: int = 100) -> Any:
    """Follow no log entry.

    Args:
        gear: The gear.
        since: Ignored.
        tail: Ignored.

    Yields:
        Nothing.
    """
    for entry in ():
        yield entry


async def measure_gear_vitals(gear: Any) -> Vitals:
    """Report a nominal gear.

    Args:
        gear: The gear.

    Returns:
        Nominal vitals.
    """
    return Vitals(status="nominal")


GearResource = type(
    "GearResource",
    (Resource[GearConfig, GearOutputs],),
    {
        "__doc__": "A gear.\n\nIt turns.",
        "resource": "gear",
        "operation_deadline_seconds": 1800,
        "on_observe": observe_gear,
        "logs": list_gear_logs,
        "follow_logs": follow_gear_logs,
        "vitals": measure_gear_vitals,
    },
)

BinConfig = type(
    "BinConfig",
    (Config,),
    {
        "__doc__": "Configuration of a bin.\n\nAttributes:\n    capacity: Parts the bin holds.",
        "__annotations__": {"capacity": ImmutableField[int]},
    },
)

BinOutputs = type(
    "BinOutputs",
    (Outputs,),
    {
        "__doc__": "Outputs of a bin.\n\nAttributes:\n    parts: Parts the bin holds now.",
        "__annotations__": {"parts": int},
    },
)

BinResource = type(
    "BinResource",
    (Resource[BinConfig, BinOutputs],),
    {"__doc__": "A bin.", "resource": "bin", "computed": True},
)


@pytest.fixture
def declared_provider() -> DeclaredProvider:
    """Provide a provider declaring a gear, implementing every capability, and a computed bin implementing none.

    Returns:
        The provider, its resource types out of name order.
    """
    return DeclaredProvider(
        distribution="acme-widgets",
        short_name="widgets",
        package="acme_widgets",
        distribution_version="1.0.0",
        sdk_version="38.1.1",
        resource_types={"gear": GearResource, "bin": BinResource},
    )
