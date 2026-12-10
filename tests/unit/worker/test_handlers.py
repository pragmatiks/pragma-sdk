"""Unit tests of the provider's side of each host request: lifecycle methods, migrations, logs and vitals."""

from datetime import UTC, datetime
from typing import Any, Literal

import pytest

from pragma_sdk.models import Resource
from pragma_sdk.protocol.frames import (
    DispatchParams,
    MigrateParams,
    MigrateResult,
    ObserveParams,
    ObserveResult,
    ResourcePayload,
    ResourceQueryParams,
)
from pragma_sdk.types import EventType, LogEntry, Vitals
from pragma_sdk.worker.handlers import RequestHandlers


type ResourceTypes = dict[str, type[Resource]]
"""The ``resource_types`` fixture's resource classes, by resource name."""


def build_payload(resource: str, config: dict[str, Any]) -> ResourcePayload:
    """Build the payload of a resource named ``main`` in the ``shop`` project.

    Args:
        resource: Resource type name.
        config: The resource's configuration.

    Returns:
        The payload.
    """
    return ResourcePayload(project_id="shop", resource=resource, name="main", config=config, tags=None)


async def run_dispatched_handler(
    request_handlers: RequestHandlers,
    event_type: Literal[EventType.CREATE, EventType.UPDATE, EventType.DELETE],
    target: ResourcePayload,
    previous_config: dict[str, Any] | None = None,
) -> Any:
    """Run the lifecycle method a dispatch names on the resource it targets.

    Args:
        request_handlers: The handlers.
        event_type: The dispatched event.
        target: The dispatched resource.
        previous_config: The resource's configuration before an update.

    Returns:
        What the lifecycle method returned.
    """
    params = DispatchParams(event_type=event_type, target=target, previous_config=previous_config, resolved_files={})
    resource_class, resource = request_handlers.build_target_resource(target, {})

    return await request_handlers.invoke_handler(params, resource, resource_class)


async def test_migration_up_runs_upgrade(request_handlers: RequestHandlers):
    """A migration up returns what the resource class's upgrade makes of the stored state."""
    params = MigrateParams(resource="widget", direction="up", config={"size": 3}, outputs={"size": 3})

    assert await request_handlers.run_migration(params) == MigrateResult(config={"size": 6}, outputs={"size": 3})


async def test_migration_down_runs_downgrade(request_handlers: RequestHandlers):
    """A migration down returns what the resource class's downgrade makes of the stored state."""
    params = MigrateParams(resource="widget", direction="down", config={"size": 3}, outputs=None)

    assert await request_handlers.run_migration(params) == MigrateResult(config={"size": 1}, outputs=None)


def test_unknown_resource_type_is_refused(request_handlers: RequestHandlers):
    """A resource type the provider does not define raises ValueError naming it."""
    with pytest.raises(ValueError, match="^Unknown resource type: sprocket$"):
        request_handlers.find_resource_class("sprocket")


async def test_observe_reports_outputs_as_plain_data(request_handlers: RequestHandlers):
    """An observe answers with the outputs on_observe returns, as plain data."""
    params = ObserveParams(target=build_payload("widget", {"size": 3}), resolved_files={})

    assert await request_handlers.run_observe(params) == ObserveResult(outputs={"size": 3})


async def test_observe_children_pending_is_refused(request_handlers: RequestHandlers):
    """ChildrenPending returned from on_observe raises ValueError."""
    params = ObserveParams(target=build_payload("nursery", {"capacity": 2}), resolved_files={})

    with pytest.raises(ValueError, match="on_observe"):
        await request_handlers.run_observe(params)


async def test_resource_logs_lists_entries_of_requested_tail(request_handlers: RequestHandlers):
    """A logs query lists the entries the resource's logs yields for the requested since and tail."""
    params = ResourceQueryParams(target=build_payload("widget", {"size": 3}), since=None, tail=7, resolved_files={})

    assert await request_handlers.run_resource_logs(params) == [
        LogEntry(timestamp=datetime(2026, 1, 1, tzinfo=UTC), level="info", message="tail 7")
    ]


async def test_resource_vitals_reports_resource_condition(request_handlers: RequestHandlers):
    """A vitals query reports the vitals the resource reads."""
    params = ResourceQueryParams(target=build_payload("widget", {"size": 1}), since=None, tail=1, resolved_files={})

    assert await request_handlers.run_resource_vitals(params) == Vitals(status="impaired")


async def test_create_runs_on_create(request_handlers: RequestHandlers):
    """A create dispatch runs on_create."""
    outputs = await run_dispatched_handler(request_handlers, EventType.CREATE, build_payload("widget", {"size": 3}))

    assert outputs.size == 3


async def test_update_runs_on_update_with_previous_config(request_handlers: RequestHandlers):
    """An update dispatch runs on_update with the previous configuration validated as the resource's Config."""
    outputs = await run_dispatched_handler(
        request_handlers, EventType.UPDATE, build_payload("widget", {"size": 3}), previous_config={"size": 8}
    )

    assert outputs.size == 8


async def test_update_without_previous_config_passes_none(request_handlers: RequestHandlers):
    """An update dispatch carrying no previous configuration runs on_update with None."""
    outputs = await run_dispatched_handler(request_handlers, EventType.UPDATE, build_payload("widget", {"size": 3}))

    assert outputs.size == 0


async def test_delete_runs_on_delete(request_handlers: RequestHandlers):
    """A delete dispatch runs on_delete."""
    outputs = await run_dispatched_handler(request_handlers, EventType.DELETE, build_payload("widget", {"size": 3}))

    assert outputs is None


async def test_delete_children_pending_is_refused(request_handlers: RequestHandlers):
    """ChildrenPending returned from on_delete raises ValueError."""
    with pytest.raises(ValueError, match="on_delete"):
        await run_dispatched_handler(request_handlers, EventType.DELETE, build_payload("nursery", {"capacity": 2}))
