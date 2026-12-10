"""Unit tests of the outputs a lifecycle method returns, normalized against its resource class."""

import re

import pytest
from pydantic import ValidationError

from pragma_sdk.models import Config, Field, Outputs, Resource
from pragma_sdk.provider.outputs import normalize_outputs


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

GearResource = type("GearResource", (Resource[GearConfig, GearOutputs],), {"__doc__": "A gear."})

BinResource = type(
    "BinResource",
    (Resource[GearConfig, GearOutputs],),
    {"__doc__": "A bin.", "__annotations__": {"outputs": None}, "outputs": None},
)


def test_no_outputs_normalize_to_none():
    """A method returning no outputs normalizes to None."""
    assert normalize_outputs(GearResource, None) is None


def test_outputs_of_class_without_outputs_class_are_refused():
    """Outputs returned by a class declaring no Outputs class are refused, telling how to declare one."""
    message = (
        "BinResource returned outputs but declares no Outputs class. "
        "Declare it as Resource[YourConfig, YourOutputs], then publish again."
    )

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        normalize_outputs(BinResource, {"ratio": 2.0})


def test_outputs_other_than_mapping_are_refused():
    """Outputs that are not a mapping fail validation against the Outputs class."""
    with pytest.raises(ValidationError):
        normalize_outputs(GearResource, 2.0)
