"""Unit tests of the introspection report built from a loaded provider or from why it failed to load."""

from typing import Literal

import pytest

from pragma_sdk.declaration.provider import DeclaredProvider
from pragma_sdk.introspection.report import build_introspection_failure, build_introspection_success
from pragma_sdk.models import Resource
from pragma_sdk.protocol.constants import OFFERED_PROTOCOL_VERSIONS
from pragma_sdk.protocol.frames import ResourceTypeCapabilities
from pragma_sdk.protocol.introspection import IntrospectionFailure
from pragma_sdk.provider.discovery import DuplicateResourceTypeError
from pragma_sdk.provider.provider import MissingObserveError, MissingOutputsError, OperationDeadlineOutOfRangeError


def test_success_reports_handshake_with_sorted_schemas(declared_provider: DeclaredProvider):
    """A loaded provider reports its handshake, each type's capabilities and each type's schema, sorted by name."""
    report = build_introspection_success(declared_provider)

    assert (report.outcome, report.protocol_versions, report.distribution, report.sdk_version) == (
        "success",
        OFFERED_PROTOCOL_VERSIONS,
        "acme-widgets",
        "38.1.1",
    )
    assert report.resource_types == [
        ResourceTypeCapabilities(
            resource="bin",
            observe=False,
            computed=True,
            logs=False,
            vitals=False,
            follow_logs=False,
            operation_deadline_seconds=None,
        ),
        ResourceTypeCapabilities(
            resource="gear",
            observe=True,
            computed=False,
            logs=True,
            vitals=True,
            follow_logs=True,
            operation_deadline_seconds=1800,
        ),
    ]
    assert [
        (schema.resource, schema.description, schema.field_descriptions, schema.output_descriptions)
        for schema in report.schemas
    ] == [
        ("bin", "A bin.", {"capacity": "Parts the bin holds."}, {"parts": "Parts the bin holds now."}),
        ("gear", "A gear.", {"teeth": "Number of teeth."}, {"ratio": "Gear ratio."}),
    ]


@pytest.mark.parametrize(
    ("error", "category"),
    [
        (MissingObserveError("gear", "acme_widgets.gears"), "missing_observe"),
        (MissingOutputsError("gear", "acme_widgets.gears"), "missing_outputs"),
        (OperationDeadlineOutOfRangeError("gear", "acme_widgets.gears"), "operation_deadline_out_of_range"),
    ],
)
def test_refused_resource_type_is_named_by_category(
    error: MissingObserveError | MissingOutputsError | OperationDeadlineOutOfRangeError,
    category: Literal["missing_observe", "missing_outputs", "operation_deadline_out_of_range"],
):
    """A refused resource type is reported under its refusal's category, naming the type, with the refusal's message."""
    assert build_introspection_failure(error) == IntrospectionFailure(
        protocol_versions=OFFERED_PROTOCOL_VERSIONS,
        outcome="failure",
        category=category,
        detail=str(error),
        resource="gear",
    )


def test_other_failure_is_import_failure_detailed_by_type():
    """Any other failure is an import failure detailed by its type and readable message, escaping what UTF-8 cannot."""
    first = type("Gear", (Resource,), {"__module__": "acme_widgets.gears", "__doc__": "A gear."})
    second = type("Gear", (Resource,), {"__module__": "acme_widgets.spares", "__doc__": "A spare gear."})
    errors = [
        ConnectionError("Refused"),
        KeyError(),
        ValueError("Refused \udc80"),
        DuplicateResourceTypeError("gear", first, second),
    ]

    assert [
        (failure.category, failure.detail, failure.resource) for failure in map(build_introspection_failure, errors)
    ] == [
        ("import_failed", "ConnectionError: Refused", None),
        ("import_failed", "KeyError", None),
        ("import_failed", "ValueError: Refused \\udc80", None),
        (
            "import_failed",
            "DuplicateResourceTypeError: Resource type 'gear' is registered by both acme_widgets.gears.Gear and "
            "acme_widgets.spares.Gear. Give each @provider.resource() class its own resource name.",
            "gear",
        ),
    ]
