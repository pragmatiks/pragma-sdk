"""Unit tests of building a provider's resources from the resource payload of a dispatch or query."""

from collections.abc import Callable
from typing import Any, Literal

import pytest

from pragma_sdk.models import Dependency, FileReference, ImmutableDependency, Resource
from pragma_sdk.protocol.frames import ResourcePayload
from pragma_sdk.worker.resource_builder import MissingResolvedFileError, ResourceBuilder


type ResourceTypes = dict[str, type[Resource]]
"""The ``resource_types`` fixture's resource classes, by resource name."""

type BuildDependencyMarker = Callable[..., dict[str, Any]]
"""The ``build_dependency_marker`` fixture's marker builder."""

WIDGET_REFERENCE = {
    "project_id": "shop",
    "resource": "widget",
    "name": "base",
    "config": {"size": 4},
    "lifecycle_state": "ready",
}
"""A widget of size 4 as the host resolves a dependency on it."""


def build_payload(resource: str, config: dict[str, Any], tags: list[str] | None = None) -> ResourcePayload:
    """Build the payload of a resource named ``main`` in the ``shop`` project.

    Args:
        resource: Resource type name.
        config: The resource's configuration.
        tags: The resource's tags.

    Returns:
        The payload.
    """
    return ResourcePayload(project_id="shop", resource=resource, name="main", config=config, tags=tags)


def test_field_reference_is_read_as_its_resolved_value(
    resource_builder: ResourceBuilder, resource_types: ResourceTypes
):
    """A resolved field-reference marker in the config is read as the value it resolved to."""
    marker = {"__field_ref__": True, "ref": {"field": "outputs.size"}, "resolved_value": 5}

    config: Any = resource_builder.build_config(resource_types["widget"], {"size": marker}, {})

    assert config.size == 5


def test_file_reference_is_read_as_its_signed_url(resource_builder: ResourceBuilder, resource_types: ResourceTypes):
    """A Pragmatiks file reference is read as its signed URL, naming the reference it was signed for."""
    resolved_files = {"pragma://files/manual.pdf": "https://files.example.com/manual.pdf?signature=1"}

    config: Any = resource_builder.build_config(
        resource_types["widget"], {"size": 1, "manual": "pragma://files/manual.pdf"}, resolved_files
    )

    assert config.manual == FileReference(
        url="https://files.example.com/manual.pdf?signature=1", name="pragma://files/manual.pdf"
    )


def test_file_reference_without_signed_url_is_refused(resource_builder: ResourceBuilder, resource_types: ResourceTypes):
    """A Pragmatiks file reference the payload carries no signed URL for raises MissingResolvedFileError."""
    with pytest.raises(MissingResolvedFileError, match="^Missing resolved file URL for pragma://files/manual.pdf$"):
        resource_builder.build_config(resource_types["widget"], {"size": 1, "manual": "pragma://files/manual.pdf"}, {})


async def test_dependency_list_resolves_each_marker_carrying_reference(
    resource_builder: ResourceBuilder, resource_types: ResourceTypes, build_dependency_marker: BuildDependencyMarker
):
    """Each marker of a dependency list resolves on its own; one without a reference or a flag exactly True does not."""
    config_data = {
        "widget": build_dependency_marker("widget", WIDGET_REFERENCE),
        "parts": [
            build_dependency_marker("widget", WIDGET_REFERENCE),
            build_dependency_marker("widget"),
            {**build_dependency_marker("widget", WIDGET_REFERENCE), "__dependency__": 1},
        ],
    }

    config: Any = resource_builder.build_config(resource_types["gadget"], config_data, {})

    assert (await config.parts[0].resolve()).config.size == 4
    with pytest.raises(RuntimeError, match="not resolved"):
        await config.parts[1].resolve()
    with pytest.raises(RuntimeError, match="not resolved"):
        await config.parts[2].resolve()


async def test_union_dependency_resolves_as_member_naming_referenced_type(
    resource_builder: ResourceBuilder, resource_types: ResourceTypes, build_dependency_marker: BuildDependencyMarker
):
    """A dependency on a union of resource types resolves as the member whose type the reference names."""
    nursery_reference = {"project_id": "shop", "resource": "nursery", "name": "base", "config": {"capacity": 2}}
    config_data = {
        "widget": build_dependency_marker("widget", WIDGET_REFERENCE),
        "holder": build_dependency_marker("nursery", nursery_reference),
    }

    config: Any = resource_builder.build_config(resource_types["gadget"], config_data, {})

    assert isinstance(await config.holder.resolve(), resource_types["nursery"])


async def test_union_dependency_naming_no_member_stays_unresolved(
    resource_builder: ResourceBuilder, resource_types: ResourceTypes, build_dependency_marker: BuildDependencyMarker
):
    """A dependency on a union whose reference names a type no member has stays unresolved."""
    config_data = {
        "widget": build_dependency_marker("widget", WIDGET_REFERENCE),
        "holder": build_dependency_marker("sprocket", {**WIDGET_REFERENCE, "resource": "sprocket"}),
    }

    config: Any = resource_builder.build_config(resource_types["gadget"], config_data, {})

    with pytest.raises(RuntimeError, match="not resolved"):
        await config.holder.resolve()


async def test_dependency_reference_failing_validation_stays_unresolved(
    resource_builder: ResourceBuilder, resource_types: ResourceTypes, build_dependency_marker: BuildDependencyMarker
):
    """A dependency whose reference does not validate as the referenced type stays unresolved."""
    reference = {**WIDGET_REFERENCE, "config": {"size": "large"}}

    config: Any = resource_builder.build_config(
        resource_types["gadget"], {"widget": build_dependency_marker("widget", reference)}, {}
    )

    with pytest.raises(RuntimeError, match="not resolved"):
        await config.widget.resolve()


async def test_dependency_reference_keys_undeclared_are_dropped(
    resource_builder: ResourceBuilder, resource_types: ResourceTypes, build_dependency_marker: BuildDependencyMarker
):
    """Config keys the referenced type does not declare are dropped, so the reference still resolves."""
    reference = {**WIDGET_REFERENCE, "config": {"size": 4, "colour": "red"}}

    config: Any = resource_builder.build_config(
        resource_types["gadget"], {"widget": build_dependency_marker("widget", reference)}, {}
    )

    assert (await config.widget.resolve()).config.size == 4


async def test_dependency_resolved_config_overrides_declared_config(
    resource_builder: ResourceBuilder, resource_types: ResourceTypes, build_dependency_marker: BuildDependencyMarker
):
    """A reference's resolved config is read in place of its declared config."""
    reference = {**WIDGET_REFERENCE, "resolved_config": {"size": 9}}

    config: Any = resource_builder.build_config(
        resource_types["gadget"], {"widget": build_dependency_marker("widget", reference)}, {}
    )

    assert (await config.widget.resolve()).config.size == 9


def test_dependency_without_resource_type_resolves_to_nothing(
    resource_builder: ResourceBuilder, build_dependency_marker: BuildDependencyMarker
):
    """A marker on a Dependency field not parameterized with a resource type resolves to nothing."""
    marker = build_dependency_marker("widget", WIDGET_REFERENCE)

    assert resource_builder.resolve_dependency("widget", Dependency, marker, {}) is None


def test_immutable_dependency_carries_its_dependency_type(resource_builder: ResourceBuilder):
    """An immutable dependency carries the Dependency type it wraps, as a single dependency."""
    field_type = ImmutableDependency[Resource]

    assert resource_builder.extract_dependency_type(field_type) == (False, Dependency[Resource])


def test_list_of_plain_values_carries_no_dependency(resource_builder: ResourceBuilder):
    """A list annotation whose items are no dependency carries no dependency."""
    assert resource_builder.extract_dependency_type(list[int]) == (False, None)


def test_union_member_without_class_origin_is_no_dependency(resource_builder: ResourceBuilder):
    """A union member whose origin is not a class, such as a Literal, is skipped among the dependency members."""
    dependency_type = Dependency[Resource]

    assert resource_builder.extract_dependency_type(Literal["none"] | dependency_type) == (False, [dependency_type])
