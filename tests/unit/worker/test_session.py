"""Unit tests of the worker session's decisions that need no connection: routes, log fields and error matching."""

import asyncio

import pytest

from pragma_sdk.exceptions import AlreadyExistsError
from pragma_sdk.protocol.frames import DispatchParams, MigrateParams, ObserveParams, ResourcePayload
from pragma_sdk.types import EventType
from pragma_sdk.worker.session import (
    MethodNotFoundError,
    build_migration_log_fields,
    build_resource_log_fields,
    build_unknown_method_route,
    find_already_exists_error,
    is_already_exists_answered,
    is_task_started,
)


WIDGET_PAYLOAD = ResourcePayload(project_id="shop", resource="widget", name="main", config={"size": 3}, tags=None)
"""A widget named ``main`` in the ``shop`` project."""


def test_already_exists_error_nested_in_group_is_found():
    """An AlreadyExistsError held at any depth of an exception group is the error found."""
    error = AlreadyExistsError("taken")
    group = ExceptionGroup("outer", [ValueError("other"), ExceptionGroup("inner", [error])])

    assert find_already_exists_error(group) is error


def test_group_without_already_exists_error_finds_nothing():
    """An exception group holding no AlreadyExistsError finds nothing."""
    assert find_already_exists_error(ExceptionGroup("outer", [ValueError("other")])) is None


def test_error_chaining_already_exists_error_finds_nothing():
    """An error that only chains an AlreadyExistsError as its cause finds nothing."""
    error = RuntimeError("wrapped")
    error.__cause__ = AlreadyExistsError("taken")

    assert find_already_exists_error(error) is None


def test_observe_answers_already_exists():
    """An observe answers an AlreadyExistsError with the already-exists code."""
    assert is_already_exists_answered(ObserveParams(target=WIDGET_PAYLOAD, resolved_files={}))


def test_update_dispatch_does_not_answer_already_exists():
    """A dispatch of another event than create does not answer an AlreadyExistsError with the already-exists code."""
    params = DispatchParams(event_type=EventType.UPDATE, target=WIDGET_PAYLOAD, previous_config=None, resolved_files={})

    assert not is_already_exists_answered(params)


async def test_task_not_yet_run_is_not_started():
    """A task whose coroutine has not run its first step is not started."""
    task = asyncio.create_task(asyncio.Queue().join())
    started = is_task_started(task)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    assert not started


async def test_unknown_method_route_refuses_method():
    """The route of a method the worker does not serve accepts any params, logs no fields and refuses the method."""
    route = build_unknown_method_route("teleport")
    params = route.params_model.model_validate({"anything": 1})

    assert route.log_fields(params) == {}

    with pytest.raises(MethodNotFoundError, match="^Method 'teleport' is not served.$"):
        await route.handler(params)


def test_migration_log_fields_name_resource_type_with_direction():
    """A migration's log fields are its resource type and direction."""
    params = MigrateParams(resource="widget", direction="up", config={}, outputs=None)

    assert build_migration_log_fields(params) == {"resource": "widget", "direction": "up"}


def test_resource_log_fields_name_resource_identity():
    """A resource's log fields are its project, resource type and name."""
    assert build_resource_log_fields(WIDGET_PAYLOAD) == {"project_id": "shop", "resource": "widget", "name": "main"}
