"""Unit tests of the naming contract of a provider distribution and the wheels published under it."""

import re

import pytest
from packaging.version import Version

from pragma_sdk.wheel_names import parse_wheel_filename_fields, require_versions_agree


WHEEL_NAME = "fubar_postgresql-1.0.0-py3-none-any.whl"
"""File name of the wheel every test reads."""


def test_dist_info_version_differing_from_metadata_is_refused():
    """A .dist-info directory naming another version than METADATA refuses the wheel."""
    with pytest.raises(ValueError, match=r"and 1\.0\.1 in fubar_postgresql-1\.0\.1\.dist-info"):
        require_versions_agree(
            Version("1.0.0"),
            "fubar_postgresql-1.0.1.dist-info",
            Version("1.0.0"),
            "fubar_postgresql-1.0.0-py3-none-any.whl",
        )


def test_filename_without_wheel_fields_is_refused():
    """A file name lacking a wheel filename's version and tags is not a wheel filename."""
    pytest.raises(ValueError, parse_wheel_filename_fields, "fubar_postgresql.whl").match("^Invalid wheel filename")


def test_directory_not_named_dist_info_is_refused():
    """A directory name without the .dist-info suffix is refused as no .dist-info directory."""
    message = f"Wheel {WHEEL_NAME} has fubar_postgresql-1.0.0, which is not a .dist-info directory"

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        require_versions_agree(Version("1.0.0"), "fubar_postgresql-1.0.0", Version("1.0.0"), WHEEL_NAME)


def test_dist_info_directory_without_valid_version_is_refused():
    """A .dist-info directory whose name carries no valid version is refused."""
    message = f"Wheel {WHEEL_NAME} has a .dist-info directory without a valid version: Invalid version: 'latest'"

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        require_versions_agree(Version("1.0.0"), "fubar_postgresql-latest.dist-info", Version("1.0.0"), WHEEL_NAME)
