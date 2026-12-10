"""Unit tests of the file references the runtime resolves for a provider."""

import re

import pytest
from pydantic import ValidationError

from pragma_sdk.models.file import FileReference, build_file_reference_context


SIGNED_URL = "https://storage.test/report.pdf?signature=abc"

FILE_CONTEXT = build_file_reference_context({"pragma://files/report.pdf": SIGNED_URL})


def test_signed_url_carries_its_reference():
    """A signed URL string validates with the reference the context names for it."""
    file = FileReference.model_validate(SIGNED_URL, context=FILE_CONTEXT)

    assert file == FileReference(url=SIGNED_URL, name="pragma://files/report.pdf")


def test_supplied_name_is_replaced_by_context():
    """With a file-references context, a supplied name is replaced by the reference of the URL."""
    file = FileReference.model_validate({"url": SIGNED_URL, "name": "pragma://files/other.pdf"}, context=FILE_CONTEXT)

    assert file.name == "pragma://files/report.pdf"


def test_unresolved_reference_is_refused():
    """A ``pragma://files/`` reference the runtime did not substitute is refused, naming the upgrade."""
    message = (
        "FileReference received unresolved file reference 'pragma://files/report.pdf'. Pragmatiks did not "
        "substitute this reference — your runtime image is likely outdated."
    )

    pytest.raises(ValidationError, FileReference.model_validate, "pragma://files/report.pdf").match(re.escape(message))


def test_schema_is_applied_reference_string():
    """The published schema is the ``pragma://files/<name>`` string a config applies."""
    assert FileReference.model_json_schema() == {
        "type": "string",
        "pattern": "^pragma://files/.+$",
        "description": "Pragmatiks file reference, `pragma://files/<name>`.",
    }
