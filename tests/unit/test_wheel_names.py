"""Unit tests of the naming contract of a provider distribution and the wheels published under it."""

import pytest
from packaging.version import Version

from pragma_sdk.wheel_names import WheelNames, build_wheel_names, require_versions_agree


def test_wheel_names_escape_distribution_name():
    """A wheel's filename and .dist-info directory carry the escaped name, its METADATA the canonical one."""
    assert build_wheel_names("fubar-postgresql", "1.0.0", "py3-none-any") == WheelNames(
        filename="fubar_postgresql-1.0.0-py3-none-any.whl",
        dist_info_directory="fubar_postgresql-1.0.0.dist-info",
        metadata_name="fubar-postgresql",
    )


def test_dist_info_version_differing_from_metadata_is_refused():
    """A .dist-info directory naming another version than METADATA refuses the wheel."""
    with pytest.raises(ValueError, match=r"and 1\.0\.1 in fubar_postgresql-1\.0\.1\.dist-info"):
        require_versions_agree(
            Version("1.0.0"),
            "fubar_postgresql-1.0.1.dist-info",
            Version("1.0.0"),
            "fubar_postgresql-1.0.0-py3-none-any.whl",
        )
