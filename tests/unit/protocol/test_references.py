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


def test_value_other_than_dict_is_no_dependency_marker():
    """A value that is not a dict, even one holding a marker's items, is no dependency marker."""
    assert is_dependency_marker(list(DEPENDENCY_MARKER.items())) is False


def test_dependency_marker_needs_every_key_with_flag_exactly_true():
    """A dict is a dependency marker, resolved or not, only with every required key and __dependency__ exactly True."""
    without_name = {key: value for key, value in DEPENDENCY_MARKER.items() if key != "name"}

    assert is_dependency_marker(DEPENDENCY_MARKER) is True
    assert is_dependency_marker({**DEPENDENCY_MARKER, "ref": {"outputs": {"url": "postgres://orders"}}}) is True
    assert is_dependency_marker(without_name) is False
    assert is_dependency_marker({**DEPENDENCY_MARKER, "__dependency__": 1}) is False


def test_value_other_than_dict_is_no_field_reference_marker():
    """A value that is not a dict, even one holding a marker's items, is no field-reference marker."""
    assert is_field_ref_marker(list(FIELD_REFERENCE_MARKER.items())) is False


def test_field_reference_marker_needs_ref_with_resolved_value_under_flag_exactly_true():
    """A dict is a field-reference marker only with ref and resolved_value keys and __field_ref__ exactly True."""
    without_resolved_value = {key: value for key, value in FIELD_REFERENCE_MARKER.items() if key != "resolved_value"}

    assert is_field_ref_marker(FIELD_REFERENCE_MARKER) is True
    assert is_field_ref_marker(without_resolved_value) is False
    assert is_field_ref_marker({**FIELD_REFERENCE_MARKER, "__field_ref__": "true"}) is False
