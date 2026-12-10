"""Unit tests of the config reference marker shapes carried inside dispatch configs."""

from pragma_sdk.protocol.references import is_field_ref_marker


FIELD_REFERENCE_MARKER = {
    "__field_ref__": True,
    "ref": {"provider": "fubar/postgresql", "resource": "database", "name": "orders", "field": "outputs.url"},
    "resolved_value": None,
}
"""A resolved field-reference marker whose resolved value is ``None``."""


def test_value_other_than_dict_is_no_field_reference_marker():
    """A value that is not a dict, even one holding a marker's items, is no field-reference marker."""
    assert is_field_ref_marker(list(FIELD_REFERENCE_MARKER.items())) is False
