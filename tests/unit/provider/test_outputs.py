"""Unit tests of the outputs a lifecycle method returns, normalized against its resource class."""

import re

import pytest
from pydantic import ValidationError

from pragma_sdk.models import Resource
from pragma_sdk.provider.outputs import normalize_outputs


def test_no_outputs_normalize_to_none(gear_resource_base: type[Resource]):
    """A method returning no outputs normalizes to None."""
    gear_class = type("Gear", (gear_resource_base,), {"__doc__": "A gear."})

    assert normalize_outputs(gear_class, None) is None


def test_outputs_of_class_without_outputs_class_are_refused(gear_resource_base: type[Resource]):
    """Outputs returned by a class declaring no Outputs class are refused, telling how to declare one."""
    bin_class = type(
        "BinResource",
        (gear_resource_base,),
        {"__doc__": "A bin.", "__annotations__": {"outputs": None}, "outputs": None},
    )
    message = (
        "BinResource returned outputs but declares no Outputs class. "
        "Declare it as Resource[YourConfig, YourOutputs], then publish again."
    )

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        normalize_outputs(bin_class, {"ratio": 2.0})


def test_outputs_other_than_mapping_are_refused(gear_resource_base: type[Resource]):
    """Outputs that are not a mapping fail validation against the Outputs class."""
    gear_class = type("Gear", (gear_resource_base,), {"__doc__": "A gear."})

    with pytest.raises(ValidationError):
        normalize_outputs(gear_class, 2.0)
