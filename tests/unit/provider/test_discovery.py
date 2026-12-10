"""Unit tests of which classes resource discovery counts as registered resource types."""

from collections.abc import Callable, Coroutine
from typing import Any, cast

from pragma_sdk.models import Resource
from pragma_sdk.provider.discovery import is_registered_resource
from pragma_sdk.provider.provider import Provider


def test_only_class_decorated_itself_is_registered(
    gear_resource_base: type[Resource], observe_gear: Callable[[Resource], Coroutine[Any, Any, None]]
):
    """A decorated class is registered; its undecorated subclass, Resource, another class and a non-class are not."""
    gear_class = Provider().resource("gear")(
        type("Gear", (gear_resource_base,), {"__doc__": "A gear.", "on_observe": observe_gear})
    )
    spur_gear_class = type("SpurGear", (gear_class,), {"__doc__": "A gear left unregistered."})

    assert (
        is_registered_resource(gear_class),
        is_registered_resource(spur_gear_class),
        is_registered_resource(Resource),
        is_registered_resource(str),
        is_registered_resource(cast("type", "gear")),
    ) == (True, False, False, False, False)
