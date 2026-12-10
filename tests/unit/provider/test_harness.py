"""Unit tests of the provider harness: lifecycle dispatch, recorded results, captured failures, seeding and resuming."""

import re
from typing import Any

import pytest
from pydantic import ValidationError

from pragma_sdk.models import RECOVERY_GUIDANCE, ChildrenPending, Config, Field, Outputs, Resource
from pragma_sdk.models.identity import ResourceIdentity
from pragma_sdk.protocol.frames import ChildResourceStatePayload
from pragma_sdk.provider.harness import EventType, ProviderHarness
from pragma_sdk.types import CopyContext, CopyResult, LifecycleState, PatchDefinition, PatchResult


GaugeConfig = type(
    "GaugeConfig",
    (Config,),
    {
        "__doc__": "Configuration of a gauge.\n\nAttributes:\n    level: Level the gauge is set to.",
        "__annotations__": {"level": Field[int]},
    },
)

GaugeOutputs = type(
    "GaugeOutputs",
    (Outputs,),
    {
        "__doc__": "Outputs of a gauge.\n\nAttributes:\n    level: Level the gauge reads.",
        "__annotations__": {"level": int},
    },
)


def build_gauge_config(level: int) -> Config:
    """Build a gauge's configuration.

    Args:
        level: Level the gauge is set to.

    Returns:
        The configuration.
    """
    return GaugeConfig.model_validate({"level": level})


def require_level(gauge: Any) -> int:
    """Read a gauge's configured level, refusing a negative one.

    Args:
        gauge: The gauge.

    Returns:
        The configured level.

    Raises:
        ValueError: If the level is negative.
    """
    if gauge.config.level < 0:
        raise ValueError("A gauge level cannot be negative.")

    return gauge.config.level


async def build_gauge(gauge: Any, previous_config: Any = None) -> Outputs:
    """Build or rebuild a gauge at its configured level.

    Args:
        gauge: The gauge.
        previous_config: Ignored.

    Returns:
        Outputs reading the configured level.
    """
    return GaugeOutputs(level=require_level(gauge))


async def observe_gauge(gauge: Any) -> Outputs | None:
    """Observe a gauge, which is absent at level 0.

    Args:
        gauge: The gauge.

    Returns:
        Outputs reading the configured level, or ``None`` at level 0.
    """
    level = require_level(gauge)

    return GaugeOutputs(level=level) if level else None


async def delete_gauge(gauge: Any) -> None:
    """Delete a gauge.

    Args:
        gauge: The gauge.
    """


async def copy_gauge(gauge: Any, context: CopyContext) -> CopyResult:
    """Copy a gauge at its configured level.

    Args:
        gauge: The gauge.
        context: The copy context, whose tags the copy carries.

    Returns:
        The copy's config and tags.
    """
    return CopyResult(config={"level": gauge.config.level}, tags=context.tags)


async def patch_gauge(gauge: Any, patch: PatchDefinition) -> PatchResult:
    """Patch a gauge.

    Args:
        gauge: The gauge.
        patch: The patch, named in the result's message.

    Returns:
        A successful result naming the patch.
    """
    return PatchResult(success=True, message=f"Applied {patch.patch_id}.")


Gauge = type(
    "Gauge",
    (Resource[GaugeConfig, GaugeOutputs],),
    {
        "__doc__": "A gauge reading its level, absent at level 0; create, update and observe refuse a negative level.",
        "resource": "gauge",
        "on_create": build_gauge,
        "on_update": build_gauge,
        "on_observe": observe_gauge,
        "on_delete": delete_gauge,
        "on_copy": copy_gauge,
        "on_patch": patch_gauge,
    },
)


async def wait_for_children(tally: Any) -> ChildrenPending:
    """Wait for children a tally never applies.

    Args:
        tally: The tally.

    Returns:
        ChildrenPending.
    """
    return ChildrenPending()


Tally = type(
    "Tally",
    (Resource[GaugeConfig, GaugeOutputs],),
    {
        "__doc__": "A resource whose create and observe wait for children it never applies; it cannot copy nor patch.",
        "resource": "tally",
        "on_create": wait_for_children,
        "on_observe": wait_for_children,
    },
)


async def misread_dial(dial: Any) -> dict[str, Any]:
    """Create a dial, returning outputs its Outputs class rejects.

    Args:
        dial: The dial.

    Returns:
        A level that is not a number.
    """
    return {"level": "loud"}


Dial = type(
    "Dial",
    (Resource[GaugeConfig, GaugeOutputs],),
    {
        "__doc__": "A dial whose create returns outputs its Outputs class rejects.",
        "resource": "dial",
        "on_create": misread_dial,
    },
)


async def assemble(assembly: Any, previous_config: Any = None) -> Outputs | ChildrenPending:
    """Apply an assembly's gauge part at its configured level, waiting until the part reports outputs.

    Args:
        assembly: The assembly.
        previous_config: Ignored.

    Returns:
        The part's outputs once it reports them, ChildrenPending before.
    """
    part = Gauge(
        project_id=assembly.project_id,
        name=f"{assembly.name}-part",
        config=build_gauge_config(assembly.config.level),
    )
    await part.apply()
    applied = await part.read()

    if applied is None or applied.outputs is None:
        return ChildrenPending()

    return applied.outputs


Assembly = type(
    "Assembly",
    (Resource[GaugeConfig, GaugeOutputs],),
    {
        "__doc__": "A computed resource made of one gauge part, named after it with a ``-part`` suffix.",
        "resource": "assembly",
        "computed": True,
        "on_create": assemble,
        "on_update": assemble,
    },
)


async def test_failed_create_is_captured():
    """An exception raised by on_create fails the result, which carries it."""
    result = await ProviderHarness().invoke_create(Gauge, "main", build_gauge_config(-1))

    assert (result.failed, type(result.error), str(result.error), result.outputs) == (
        True,
        ValueError,
        "A gauge level cannot be negative.",
        None,
    )


async def test_invalid_outputs_are_captured():
    """Outputs the resource's Outputs class rejects fail the result with the validation error."""
    result = await ProviderHarness().invoke_create(Dial, "main", build_gauge_config(1))

    assert result.failed
    assert isinstance(result.error, ValidationError)


async def test_observe_returning_children_pending_is_refused():
    """An on_observe returning ChildrenPending fails the result, naming the method."""
    result = await ProviderHarness().invoke_observe(Tally, "main", build_gauge_config(1))
    message = (
        "Tally.on_observe ran to its end and returned ChildrenPending, which only on_create and on_update may "
        "return. Remove that return from on_observe, then publish the provider again."
    )

    assert (result.failed, type(result.error), str(result.error)) == (True, ValueError, message)


async def test_waiting_without_pending_child_is_refused():
    """A create returning ChildrenPending after applying no child fails with the platform's reason."""
    result = await ProviderHarness().invoke_create(Tally, "main", build_gauge_config(1))
    message = (
        "Resource test/local/tally/main asked to wait for its children, but it applied no child that was not "
        f"ready. {RECOVERY_GUIDANCE}"
    )

    assert (result.failed, type(result.error), str(result.error)) == (True, RuntimeError, message)


async def test_settled_child_resumes_its_waiting_owner():
    """A create waits on the new child it applied, PENDING, until the test sets it READY and resumes the owner."""
    harness = ProviderHarness()
    config = build_gauge_config(3)
    part = harness.build_identity(Gauge, "rig-part")

    waiting = await harness.invoke_create(Assembly, "rig", config)
    children = harness.children(harness.build_identity(Assembly, "rig"))
    harness.set_child_state(part, LifecycleState.READY, {"level": 3})
    resumed = await harness.resume(Assembly, "rig", config)

    assert (waiting.success, waiting.children_pending, waiting.outputs) == (True, True, None)
    assert children == {
        part: ChildResourceStatePayload(lifecycle_state=LifecycleState.PENDING, config={"level": 3}, outputs=None)
    }
    assert (resumed.outputs, [(event.event_type, event.previous_config) for event in harness.events]) == (
        GaugeOutputs(level=3),
        [(EventType.CREATE, None), (EventType.UPDATE, None)],
    )


async def test_delete_forgets_completed_config():
    """A create records its result, normalized outputs and completed config, and a delete forgets that config."""
    harness = ProviderHarness()
    config = build_gauge_config(2)

    created = await harness.invoke_create(Gauge, "main", config)
    completed = harness.completed_configs
    deleted = await harness.invoke_delete(Gauge, "main", config)

    assert (created.normalized_outputs, created.children_pending, completed) == (
        {"level": 2},
        False,
        {(Gauge, "main"): config},
    )
    assert (deleted.success, harness.results, harness.completed_configs) == (True, [created, deleted], {})


async def test_copy_records_copy_result():
    """A copy's result is recorded on a successful result."""
    context = CopyContext(target_name="main-copy", tags=["env:preview"])

    result = await ProviderHarness().invoke_copy(Gauge, "main", build_gauge_config(2), context)

    assert (result.success, result.copy_result) == (True, CopyResult(config={"level": 2}, tags=["env:preview"]))


async def test_unsupported_copy_is_captured():
    """A copy of a resource without on_copy fails the result with NotImplementedError."""
    result = await ProviderHarness().invoke_copy(Tally, "main", build_gauge_config(2), CopyContext(target_name="copy"))

    assert (result.failed, type(result.error), str(result.error)) == (
        True,
        NotImplementedError,
        "Tally does not support on_copy()",
    )


async def test_patch_records_patch_result():
    """A patch's result is recorded on a successful result."""
    result = await ProviderHarness().invoke_patch(Gauge, "main", build_gauge_config(2), PatchDefinition(patch_id="v2"))

    assert (result.success, result.patch_result) == (True, PatchResult(success=True, message="Applied v2."))


async def test_unsupported_patch_is_captured():
    """A patch of a resource without on_patch fails the result with NotImplementedError."""
    result = await ProviderHarness().invoke_patch(Tally, "main", build_gauge_config(2), PatchDefinition(patch_id="v2"))

    assert (result.failed, type(result.error), str(result.error)) == (
        True,
        NotImplementedError,
        "Tally does not support on_patch()",
    )


def test_seed_outside_harness_project_is_refused():
    """A seeded resource whose identity names another project is refused."""
    identity = ResourceIdentity(project_id="shop", provider="test/local", resource="gauge", name="main")
    message = (
        "Seeded resource shop::test/local::gauge::main is outside the harness project 'harness-test'; "
        "build its identity with build_identity."
    )

    pytest.raises(
        ValueError, ProviderHarness().seed_resource, identity, {"level": 1}, None, LifecycleState.READY
    ).match(f"^{re.escape(message)}$")


async def test_clear_forgets_history():
    """Clearing forgets events, results, completed configs and seeded resources."""
    harness = ProviderHarness()
    owner = harness.build_identity(Gauge, "main")
    part = harness.build_identity(Gauge, "part")

    await harness.invoke_create(Gauge, "main", build_gauge_config(2))
    harness.seed_resource(part, {"level": 1}, owner, LifecycleState.READY)
    seeded = harness.children(owner)
    harness.clear()

    assert seeded == {
        part: ChildResourceStatePayload(lifecycle_state=LifecycleState.READY, config={"level": 1}, outputs=None)
    }
    assert (harness.events, harness.results, harness.completed_configs, harness.children(owner)) == ([], [], {}, {})


async def test_resume_returns_failed_observe():
    """A resume whose observe fails returns that result and runs nothing more."""
    harness = ProviderHarness()

    result = await harness.resume(Gauge, "main", build_gauge_config(-1))

    assert (result.failed, [event.event_type for event in harness.events]) == (True, [EventType.OBSERVE])


async def test_resume_creates_absent_object():
    """A resume whose observe finds no object runs on_create."""
    harness = ProviderHarness()

    result = await harness.resume(Gauge, "main", build_gauge_config(0))

    assert (result.outputs, [event.event_type for event in harness.events]) == (
        GaugeOutputs(level=0),
        [EventType.OBSERVE, EventType.CREATE],
    )


async def test_resume_updates_from_completed_config():
    """A resume whose observe finds the object runs on_update with the last completed config."""
    harness = ProviderHarness()
    await harness.invoke_create(Gauge, "main", build_gauge_config(1))

    result = await harness.resume(Gauge, "main", build_gauge_config(2))

    assert (result.outputs, [(event.event_type, event.previous_config) for event in harness.events]) == (
        GaugeOutputs(level=2),
        [(EventType.CREATE, None), (EventType.OBSERVE, None), (EventType.UPDATE, build_gauge_config(1))],
    )
