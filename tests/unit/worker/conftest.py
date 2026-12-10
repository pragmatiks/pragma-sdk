"""Fixtures of the worker unit tests: a provider's resource classes, the objects serving them and an executor."""

from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import pytest

from pragma_sdk.models import (
    ChildrenPending,
    Config,
    Dependency,
    Field,
    FileField,
    Outputs,
    Resource,
)
from pragma_sdk.types import LogEntry, Vitals
from pragma_sdk.worker.executor import RequestScopedExecutor
from pragma_sdk.worker.handlers import RequestHandlers
from pragma_sdk.worker.resource_builder import ResourceBuilder


WidgetConfig = type(
    "WidgetConfig",
    (Config,),
    {
        "__doc__": "Configuration of a widget.\n\nAttributes:\n    size: Size of the widget.\n    manual: Its manual.",
        "__annotations__": {"size": Field[int], "manual": FileField | None},
        "manual": None,
    },
)

WidgetOutputs = type(
    "WidgetOutputs",
    (Outputs,),
    {
        "__doc__": "Outputs of a widget.\n\nAttributes:\n    size: Size the widget was built at.",
        "__annotations__": {"size": int},
    },
)


async def build_widget(widget: Any) -> Outputs:
    """Build or observe a widget.

    Args:
        widget: The widget.

    Returns:
        The widget's configured size.
    """
    return WidgetOutputs(size=widget.config.size)


async def rebuild_widget(widget: Any, previous_config: Any) -> Outputs:
    """Rebuild a widget.

    Args:
        widget: The widget.
        previous_config: The widget's configuration before the update.

    Returns:
        The size the widget had before the update, 0 without one.
    """
    return WidgetOutputs(size=previous_config.size if previous_config else 0)


async def delete_widget(widget: Any) -> None:
    """Delete a widget.

    Args:
        widget: The widget.
    """


async def list_widget_logs(widget: Any, since: datetime | None = None, tail: int = 100) -> AsyncIterator[LogEntry]:
    """Yield one entry naming the requested tail.

    Args:
        widget: The widget.
        since: Ignored.
        tail: Named in the entry's message.

    Yields:
        One entry.
    """
    yield LogEntry(timestamp=datetime(2026, 1, 1, tzinfo=UTC), level="info", message=f"tail {tail}")


async def measure_widget_vitals(widget: Any) -> Vitals:
    """Report a widget impaired below size 2.

    Args:
        widget: The widget.

    Returns:
        The widget's vitals.
    """
    return Vitals(status="impaired" if widget.config.size < 2 else "nominal")


def upgrade_widget(widget_class: Any, config: dict, outputs: dict | None) -> tuple[dict, dict | None]:
    """Double a stored widget's size.

    Args:
        widget_class: The widget class.
        config: The stored configuration.
        outputs: The stored outputs.

    Returns:
        The configuration with its size doubled, and the outputs.
    """
    return {**config, "size": config["size"] * 2}, outputs


def downgrade_widget(widget_class: Any, config: dict, outputs: dict | None) -> tuple[dict, dict | None]:
    """Halve a stored widget's size.

    Args:
        widget_class: The widget class.
        config: The stored configuration.
        outputs: The stored outputs.

    Returns:
        The configuration with its size halved, and the outputs.
    """
    return {**config, "size": config["size"] // 2}, outputs


WidgetResource = type(
    "WidgetResource",
    (Resource[WidgetConfig, WidgetOutputs],),
    {
        "__doc__": "A widget, built at its configured size; an update reports the size it had before.",
        "resource": "widget",
        "on_create": build_widget,
        "on_update": rebuild_widget,
        "on_delete": delete_widget,
        "on_observe": build_widget,
        "logs": list_widget_logs,
        "vitals": measure_widget_vitals,
        "upgrade": classmethod(upgrade_widget),
        "downgrade": classmethod(downgrade_widget),
    },
)

NurseryConfig = type(
    "NurseryConfig",
    (Config,),
    {
        "__doc__": "Configuration of a nursery.\n\nAttributes:\n    capacity: Number of children.",
        "__annotations__": {"capacity": Field[int]},
    },
)

NurseryOutputs = type(
    "NurseryOutputs",
    (Outputs,),
    {
        "__doc__": "Outputs of a nursery.\n\nAttributes:\n    capacity: Number of children.",
        "__annotations__": {"capacity": int},
    },
)


async def wait_for_children(nursery: Any) -> ChildrenPending:
    """Wait for a nursery's children, which only on_create and on_update may do.

    Args:
        nursery: The nursery.

    Returns:
        ChildrenPending.
    """
    return ChildrenPending()


NurseryResource = type(
    "NurseryResource",
    (Resource[NurseryConfig, NurseryOutputs],),
    {
        "__doc__": "A resource whose every lifecycle method waits for its children.",
        "resource": "nursery",
        "on_create": wait_for_children,
        "on_delete": wait_for_children,
        "on_observe": wait_for_children,
    },
)

GadgetConfig = type(
    "GadgetConfig",
    (Config,),
    {
        "__doc__": (
            "Configuration of a gadget, which depends on widgets.\n\nAttributes:\n"
            "    widget: The widget the gadget is mounted on.\n    parts: Widgets the gadget is assembled from.\n"
            "    holder: A widget or a nursery holding the gadget."
        ),
        "__annotations__": {
            "widget": Dependency[WidgetResource],
            "parts": list[Dependency[WidgetResource]],
            "holder": Dependency[WidgetResource] | Dependency[NurseryResource] | None,
        },
        "parts": [],
        "holder": None,
    },
)

GadgetOutputs = type(
    "GadgetOutputs",
    (Outputs,),
    {
        "__doc__": "Outputs of a gadget.\n\nAttributes:\n    widget_size: Size of the widget the gadget is mounted on.",
        "__annotations__": {"widget_size": int},
    },
)

GadgetResource = type(
    "GadgetResource",
    (Resource[GadgetConfig, GadgetOutputs],),
    {"__doc__": "A gadget mounted on a widget.", "resource": "gadget"},
)


@pytest.fixture
def resource_types() -> dict[str, type[Resource]]:
    """Provide the provider's resource classes.

    Returns:
        The widget, nursery and gadget classes, by resource name.
    """
    return {
        resource_class.resource: resource_class for resource_class in (WidgetResource, NurseryResource, GadgetResource)
    }


@pytest.fixture
def resource_builder() -> ResourceBuilder:
    """Provide a resource builder.

    Returns:
        A resource builder.
    """
    return ResourceBuilder()


@pytest.fixture
def request_handlers(resource_types: dict[str, type[Resource]], resource_builder: ResourceBuilder) -> RequestHandlers:
    """Provide the handlers serving the provider's resource classes.

    Args:
        resource_types: The provider's resource classes.
        resource_builder: The resource builder.

    Returns:
        The request handlers.
    """
    return RequestHandlers(resource_types, resource_builder)


@pytest.fixture
def build_dependency_marker() -> Callable[..., dict[str, Any]]:
    """Provide a builder of the dependency markers a resource payload's config carries.

    Returns:
        A function building a marker, as ``build(resource, ref=None)``.
    """

    def build(resource: str, ref: dict[str, Any] | None = None) -> dict[str, Any]:
        """Build a dependency marker on a resource of the ``shop`` project named ``base``.

        Args:
            resource: Resource type name the marker names.
            ref: The referenced resource as the host resolved it, or ``None``
                for a marker carrying no resolved reference.

        Returns:
            The marker.
        """
        marker = {
            "__dependency__": True,
            "project_id": "shop",
            "provider": "acme/widgets",
            "resource": resource,
            "name": "base",
        }

        return marker if ref is None else {**marker, "ref": ref}

    return build


@pytest.fixture
def request_scoped_executor() -> Iterator[RequestScopedExecutor]:
    """Provide the worker's default executor, holding no work.

    Yields:
        The executor; it is shut down after the test.
    """
    executor = RequestScopedExecutor()

    yield executor

    executor.shutdown()
