"""Unit tests of the child applies and reads the provider harness brokers as the platform does."""

import re
from typing import Any

import pytest

from pragma_sdk.exceptions import CallbackRefusedError
from pragma_sdk.models.identity import ResourceIdentity
from pragma_sdk.protocol.frames import ChildResourceStatePayload
from pragma_sdk.provider.harness_children import BrokeredResource, HarnessChildBroker
from pragma_sdk.types import LifecycleState


OWNER = ResourceIdentity(project_id="shop", provider="acme/widgets", resource="assembly", name="rig")
"""The dispatched resource every test pass runs for."""

RIVAL = ResourceIdentity(project_id="shop", provider="acme/widgets", resource="assembly", name="spare")
"""Another resource of the harness project, owner of what the tests call foreign."""


def build_part_data(level: int) -> dict[str, Any]:
    """Build the data a pass applies for the gauge named ``part``.

    Args:
        level: The gauge's configured level.

    Returns:
        The serialized resource data.
    """
    return {"provider": "acme/widgets", "resource": "gauge", "name": "part", "config": {"level": level}}


def build_part_record(owner: ResourceIdentity | None, lifecycle_state: LifecycleState) -> BrokeredResource:
    """Build the record of the gauge named ``part`` at level 1, its outputs reporting that level.

    Args:
        owner: Its owner, or ``None`` for no owner.
        lifecycle_state: Its lifecycle state.

    Returns:
        The brokered record.
    """
    return BrokeredResource(
        owner, ChildResourceStatePayload(lifecycle_state=lifecycle_state, config={"level": 1}, outputs={"level": 1})
    )


async def test_apply_of_live_resource_owned_by_another_is_refused():
    """An apply of a live resource another resource owns is refused, and once it is DELETED it is applied anew."""
    broker = HarnessChildBroker("shop")
    part = broker.build_identity("acme/widgets", "gauge", "part")
    broker.resources[part] = build_part_record(RIVAL, LifecycleState.READY)
    context = broker.bind(OWNER)
    message = (
        "Resource acme/widgets/gauge/part is already owned by acme/widgets/assembly/spare. "
        "Delete it before another resource can own it."
    )

    with pytest.raises(CallbackRefusedError, match=f"^{re.escape(message)}$"):
        await context.apply_resource(build_part_data(1))

    broker.resources[part] = build_part_record(RIVAL, LifecycleState.DELETED)
    await context.apply_resource(build_part_data(1))

    assert broker.resources[part] == BrokeredResource(
        OWNER, ChildResourceStatePayload(lifecycle_state=LifecycleState.PENDING, config={"level": 1}, outputs=None)
    )


async def test_apply_of_unowned_resource_is_refused():
    """An apply of a live resource no resource owns is refused, naming the would-be owner."""
    broker = HarnessChildBroker("shop")
    broker.resources[broker.build_identity("acme/widgets", "gauge", "part")] = build_part_record(
        None, LifecycleState.READY
    )
    message = (
        "Resource acme/widgets/gauge/part already exists and is owned by no resource. "
        "Delete it before acme/widgets/assembly/rig can own it."
    )

    with pytest.raises(CallbackRefusedError, match=f"^{re.escape(message)}$"):
        await broker.bind(OWNER).apply_resource(build_part_data(1))


async def test_reapplied_child_restarts_pending_only_when_changed():
    """Re-applying an unchanged READY child keeps it and waits for nothing; a changed config restarts it PENDING."""
    broker = HarnessChildBroker("shop")
    part = broker.build_identity("acme/widgets", "gauge", "part")
    broker.resources[part] = build_part_record(OWNER, LifecycleState.READY)
    context = broker.bind(OWNER)

    await context.apply_resource(build_part_data(1))
    unchanged = (broker.resources[part], context.has_nothing_pending())
    await context.apply_resource(build_part_data(2))

    assert unchanged == (build_part_record(OWNER, LifecycleState.READY), True)
    assert (broker.resources[part].state, context.has_nothing_pending()) == (
        ChildResourceStatePayload(lifecycle_state=LifecycleState.PENDING, config={"level": 2}, outputs=None),
        False,
    )


async def test_read_without_live_resource_finds_none():
    """A read finds nothing where no resource has the identity, or where the one that had it is DELETED."""
    broker = HarnessChildBroker("shop")
    context = broker.bind(OWNER)
    absent = await context.read_resource("acme/widgets", "gauge", "part")
    broker.resources[broker.build_identity("acme/widgets", "gauge", "part")] = build_part_record(
        RIVAL, LifecycleState.DELETED
    )
    deleted = await context.read_resource("acme/widgets", "gauge", "part")

    assert (absent, deleted) == (None, None)


async def test_read_of_resource_owned_by_another_is_refused():
    """A read of a live resource the dispatched resource does not own is refused with the platform's reason."""
    broker = HarnessChildBroker("shop")
    broker.resources[broker.build_identity("acme/widgets", "gauge", "part")] = build_part_record(
        None, LifecycleState.READY
    )
    message = (
        "Resource acme/widgets/gauge/part is not owned by this operation. "
        "Declare it as a dependency and read its resolved configuration."
    )

    with pytest.raises(CallbackRefusedError, match=f"^{re.escape(message)}$"):
        await broker.bind(OWNER).read_resource("acme/widgets", "gauge", "part")
