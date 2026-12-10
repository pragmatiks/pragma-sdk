"""Unit tests of the config reference marker shapes carried inside dispatch configs."""

from pragma_sdk.protocol.references import is_dependency_marker, is_field_ref_marker


DEPENDENCY_MARKER = {
    "__dependency__": True,
    "project_id": "project-1",
    "provider": "fubar/postgresql",
    "resource": "database",
    "name": "orders",
}
"""An unresolved dependency marker."""

FIELD_REFERENCE_MARKER = {
    "__field_ref__": True,
    "ref": {"provider": "fubar/postgresql", "resource": "database", "name": "orders", "field": "outputs.url"},
    "resolved_value": None,
}
"""A resolved field-reference marker whose resolved value is ``None``."""


def test_malformed_marker_shape_is_no_marker():
    """A non-dict, a dict missing a required key, or a flag other than exactly True is no marker."""
    without_name = {key: value for key, value in DEPENDENCY_MARKER.items() if key != "name"}
    without_resolved_value = {key: value for key, value in FIELD_REFERENCE_MARKER.items() if key != "resolved_value"}

    assert is_field_ref_marker(list(FIELD_REFERENCE_MARKER.items())) is False
    assert is_field_ref_marker(without_resolved_value) is False
    assert is_field_ref_marker({**FIELD_REFERENCE_MARKER, "__field_ref__": "true"}) is False
    assert is_dependency_marker(list(DEPENDENCY_MARKER.items())) is False
    assert is_dependency_marker(without_name) is False
    assert is_dependency_marker({**DEPENDENCY_MARKER, "__dependency__": 1}) is False
