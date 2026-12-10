"""Unit tests of reading a short description and field descriptions from Google-style docstrings."""

from pragma_sdk.docstrings import extract_short_description, parse_attributes_section


def test_short_description_is_first_paragraph():
    """The short description joins the lines of the first paragraph; an absent or blank docstring has none."""
    docstrings = [
        None,
        "  \n\n  ",
        """Bucket holding the
    shop's assets.

    Attributes:
        name: Bucket name.
    """,
        "  Bucket holding the shop's assets.\n",
    ]

    assert [extract_short_description(docstring) for docstring in docstrings] == [
        None,
        None,
        "Bucket holding the shop's assets.",
        "Bucket holding the shop's assets.",
    ]


def test_docstring_without_attributes_has_no_field_descriptions():
    """An absent docstring, one without an Attributes section, or an empty section describes no field."""
    assert parse_attributes_section(None) == {}
    assert parse_attributes_section("Bucket configuration.\n\n    Returns:\n        A bucket.\n") == {}
    assert parse_attributes_section("Bucket configuration.\n\n    Attributes:\n") == {}


def test_attribute_descriptions_continue_on_deeper_lines():
    """A field's description joins its deeper-indented lines, with or without a type, on its line or the next."""
    docstring = """Bucket configuration.

    Attributes:
        name: Bucket name.
        location (str): Region holding the bucket,
            such as europe-west4.
        labels:
            Labels set on the bucket.
    """

    assert parse_attributes_section(docstring) == {
        "name": "Bucket name.",
        "location": "Region holding the bucket, such as europe-west4.",
        "labels": "Labels set on the bucket.",
    }


def test_attributes_end_at_next_section():
    """A section header at the Attributes section's indent ends the field descriptions."""
    docstring = """Bucket configuration.

    Attributes:
        name: Bucket name.

    Note:
        versioning: Not a field.
    """

    assert parse_attributes_section(docstring) == {"name": "Bucket name."}


def test_attributes_end_at_dedented_line():
    """A line that is no field and not indented deeper than the field ends the field descriptions."""
    docstring = """Bucket configuration.

    Attributes:
        name: Bucket name.
    Buckets are created in the project's region.
        versioning: Not a field.
    """

    assert parse_attributes_section(docstring) == {"name": "Bucket name."}


def test_prose_before_first_attribute_is_skipped():
    """Lines of the Attributes section before its first field describe no field."""
    docstring = """Bucket configuration.

    Attributes:
        The fields below are set at creation.
        name: Bucket name.
    """

    assert parse_attributes_section(docstring) == {"name": "Bucket name."}
