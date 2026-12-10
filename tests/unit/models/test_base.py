"""Unit tests of the Config, Outputs and Resource base classes and their type checks."""

import re
import typing
from typing import Annotated, Any, ForwardRef

import pydantic
import pytest
from pydantic import create_model

from pragma_sdk.models.base import (
    Config,
    Outputs,
    Resource,
    derive_outputs_class,
    drop_undeclared_config_keys,
    expand_type_alias,
    find_dependency_forward_ref,
    is_valid_config_field,
)
from pragma_sdk.models.file import FileReference
from pragma_sdk.models.references import (
    Dependency,
    Field,
    FieldReference,
    FileField,
    Immutable,
    ImmutableDependency,
    ImmutableField,
)


ServiceConfig = create_model(
    "ServiceConfig",
    __base__=Config,
    __doc__=(
        "Service settings.\n\nAttributes:\n    region: Region.\n    zone: Zone.\n"
        "    name: Name.\n    replicas: Replicas."
    ),
    region=(ImmutableField[str], ...),
    zone=(ImmutableField[int] | None, None),
    name=(Field[str], ...),
    replicas=(ImmutableField[str], pydantic.Field(alias="replica_names")),
)


async def copy_database(resource: Any, context: Any) -> None:
    """Copy a database, doing nothing.

    Args:
        resource: The database being copied.
        context: The copy operation.
    """


async def patch_database(resource: Any, patch: Any) -> None:
    """Patch a database, doing nothing.

    Args:
        resource: The database being patched.
        patch: The patch to apply.
    """


def test_subscripted_alias_expands_with_its_arguments():
    """A subscripted immutable alias expands to its annotated value with the argument substituted."""
    expanded = expand_type_alias(ImmutableDependency[Resource])

    assert typing.get_origin(expanded) is Annotated
    assert typing.get_args(expanded)[0] == Dependency[Resource]
    assert isinstance(typing.get_args(expanded)[1], Immutable)


def test_generic_alias_expands_to_substituted_union():
    """A subscripted field alias expands to the union of its argument and a field reference."""
    assert expand_type_alias(Field[int]) == int | FieldReference


def test_bare_alias_expands_to_its_value():
    """An alias without parameters expands to the type it stands for."""
    assert expand_type_alias(FileField) == FileReference | FieldReference


@pytest.mark.parametrize(
    "annotation",
    [
        pytest.param(FileField, id="file-field"),
        pytest.param(Dependency[Resource], id="dependency"),
        pytest.param(ImmutableDependency[Resource], id="immutable-dependency"),
        pytest.param(FileReference, id="file-reference"),
        pytest.param(list[Field[str]], id="list-of-fields"),
        pytest.param(Field[str] | None, id="optional-field"),
        pytest.param(Field[str] | Field[int], id="union-of-fields"),
    ],
)
def test_config_field_shape_is_accepted(annotation: Any):
    """Every documented Config field shape is accepted."""
    assert is_valid_config_field(annotation)


def test_union_of_bare_types_is_refused():
    """A union of bare types is not a Config field shape."""
    assert not is_valid_config_field(str | int)


def test_config_with_bare_field_is_refused():
    """A Config subclass declaring a bare type is refused, pointing to Field[SecretStr] for secrets."""
    message = (
        "Config field 'port' on BareConfig must use Field[T], ImmutableField[T], Dependency[T], or "
        "ImmutableDependency[T] — bare types are not allowed. Declare a secret as Field[SecretStr]"
    )

    pytest.raises(
        TypeError,
        create_model,
        "BareConfig",
        __base__=Config,
        __doc__="Bare.\n\nAttributes:\n    port: Port.",
        port=(str, ...),
    ).match(f"^{re.escape(message)}$")


def test_config_with_forward_dependency_is_refused():
    """A Config subclass declaring a dependency on a string forward reference is refused."""
    message = (
        'Forward reference "Resource" in Dependency declaration on ForwardConfig.database is not supported. '
        "Move Resource above ForwardConfig or import it directly."
    )

    pytest.raises(
        TypeError,
        create_model,
        "ForwardConfig",
        __base__=Config,
        __doc__="Forward.\n\nAttributes:\n    database: Database.",
        database=(Dependency["Resource"], ...),
    ).match(f"^{re.escape(message)}$")


def test_config_without_docstring_is_refused():
    """A Config subclass declaring fields without a docstring is refused."""
    message = "Config class 'UndocumentedConfig' must have a docstring."

    pytest.raises(TypeError, create_model, "UndocumentedConfig", __base__=Config, port=(Field[int], ...)).match(
        f"^{re.escape(message)}$"
    )


def test_config_without_own_fields_needs_no_docstring():
    """A Config subclass declaring no field of its own needs no docstring."""
    assert create_model("EmptyConfig", __base__=Config).model_fields == {}


def test_outputs_without_attributes_section_warns():
    """An Outputs subclass whose docstring documents no Attributes section draws a warning."""
    message = "Outputs class 'ServerOutputs' should document fields in a Google-style Attributes section."

    with pytest.warns(UserWarning, match=f"^{re.escape(message)}$"):
        create_model("ServerOutputs", __base__=Outputs, __doc__="Server outputs.", host=(str, ...))


def test_config_schema_marks_immutable_fields():
    """The Config schema marks every immutable property, optional ones included, and the definition they share."""
    schema = ServiceConfig.model_json_schema()

    assert {name: definition.get("immutable", False) for name, definition in schema["properties"].items()} == {
        "region": True,
        "zone": True,
        "name": False,
        "replica_names": True,
    }
    assert schema["$defs"]["ImmutableField_str_"]["immutable"] is True


def test_config_schema_without_immutable_fields_is_unmarked(database_config_class: type[Config]):
    """The schema of a Config without immutable fields carries no immutable marker."""
    schema = database_config_class.model_json_schema()

    assert all(
        "immutable" not in definition for definition in [*schema["properties"].values(), *schema["$defs"].values()]
    )


def test_resource_overriding_copy_supports_copy(database_class: type[Resource]):
    """Only a resource type overriding on_copy supports copying."""
    copyable_database_class = type(
        "CopyableDatabase", (database_class,), {"__doc__": "A copyable database.", "on_copy": copy_database}
    )

    assert copyable_database_class.supports_copy()
    assert not database_class.supports_copy()


def test_resource_overriding_patch_supports_patch(database_class: type[Resource]):
    """Only a resource type overriding on_patch supports patching."""
    patchable_database_class = type(
        "PatchableDatabase", (database_class,), {"__doc__": "A patchable database.", "on_patch": patch_database}
    )

    assert patchable_database_class.supports_patch()
    assert not database_class.supports_patch()


def test_undeclared_config_keys_are_dropped(database_class: type[Resource]):
    """Keys a strict Config does not declare are dropped and named, sorted."""
    assert drop_undeclared_config_keys(database_class, {"size": 10, "zone": "b", "backup": True}) == (
        {"size": 10},
        ["backup", "zone"],
    )


def test_declared_config_is_kept(database_class: type[Resource]):
    """A config carrying only declared keys is returned itself."""
    config = {"size": 10}

    assert drop_undeclared_config_keys(database_class, config) == (config, [])
    assert drop_undeclared_config_keys(database_class, config)[0] is config


def test_config_of_untyped_resource_is_unfiltered():
    """A resource type whose config is not a Config subclass keeps every key."""
    assert drop_undeclared_config_keys(Resource, {"size": 10, "zone": "b"}) == ({"size": 10, "zone": "b"}, [])


def test_optional_outputs_class_is_derived(database_class: type[Resource], database_outputs_class: type[Outputs]):
    """The Outputs class of an ``OutputsT | None`` field is derived."""
    assert derive_outputs_class(database_class) is database_outputs_class


def test_required_outputs_class_is_derived(database_class: type[Resource], database_outputs_class: type[Outputs]):
    """The Outputs class of a field declaring it alone is derived."""
    replica_database_class = create_model(
        "ReplicaDatabase",
        __base__=database_class,
        __doc__="A database whose outputs are always present.",
        outputs=(database_outputs_class, ...),
    )

    assert derive_outputs_class(replica_database_class) is database_outputs_class


def test_unparameterized_resource_derives_no_outputs_class():
    """A resource whose outputs field names no Outputs class derives none."""
    assert derive_outputs_class(Resource) is None


@pytest.mark.parametrize(
    "annotation",
    [
        pytest.param(ForwardRef("Dependency['Resource']"), id="deferred-annotation"),
        pytest.param(ImmutableDependency["Resource"], id="immutable-dependency"),
        pytest.param(list[Dependency["Resource"]], id="list"),
        pytest.param(Dependency["Resource"] | None, id="optional"),
    ],
)
def test_dependency_forward_reference_is_found(annotation: Any):
    """A string forward reference inside a Dependency is found through aliases, lists and unions."""
    assert find_dependency_forward_ref(annotation) == "Resource"


@pytest.mark.parametrize(
    "annotation",
    [
        pytest.param(ForwardRef("list[str]"), id="deferred-annotation"),
        pytest.param(Dependency[Resource], id="dependency"),
        pytest.param(Field["Resource"], id="field"),
    ],
)
def test_annotation_without_dependency_forward_reference_finds_none(annotation: Any):
    """An annotation without a string forward reference inside a Dependency finds none."""
    assert find_dependency_forward_ref(annotation) is None
