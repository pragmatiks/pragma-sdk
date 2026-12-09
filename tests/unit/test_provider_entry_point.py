"""Unit tests of the ``pragma.provider`` entry point a wheel declares its provider with."""

import re

import pytest

from pragma_sdk.provider_entry_point import (
    EntryPointsDistribution,
    find_provider_entry_point,
    is_module_in_package,
    parse_entry_points,
)


WHEEL_NAME = "postgresql-1.0.0-py3-none-any.whl"
"""File name of the wheel every test reads."""


def test_entry_points_not_in_utf8_are_refused():
    """An entry_points.txt that does not decode as UTF-8 is refused."""
    message = f"Wheel {WHEEL_NAME} has an entry_points.txt that is not UTF-8: "

    pytest.raises(ValueError, parse_entry_points, b"[pragma.provider]\n\xff\n", WHEEL_NAME).match(
        f"^{re.escape(message)}"
    )


def test_entry_line_without_equals_sign_is_refused():
    """An entry_points.txt line holding a name but no '=' is refused, telling how to write an entry."""
    message = (
        f"Wheel {WHEEL_NAME} has an entry_points.txt entry line without '='; write each entry as 'name = reference'"
    )

    pytest.raises(ValueError, parse_entry_points, b"[pragma.provider]\npostgresql\n", WHEEL_NAME).match(
        f"^{re.escape(message)}$"
    )


def test_entry_with_empty_reference_is_refused():
    """An entry whose reference is empty is refused as neither 'module' nor 'module:object'."""
    message = f"Wheel {WHEEL_NAME} has an entry_points.txt entry whose reference is not 'module' or 'module:object'"

    pytest.raises(ValueError, parse_entry_points, b"[pragma.provider]\npostgresql = \n", WHEEL_NAME).match(
        f"^{re.escape(message)}$"
    )


def test_entry_name_declared_twice_in_group_is_refused():
    """An entry name declared twice in one group, across two sections, is refused."""
    entry_points = b"[pragma.provider]\npostgresql = postgresql\n[pragma.provider]\npostgresql = fubar_postgresql\n"
    message = f"Wheel {WHEEL_NAME} has an entry_points.txt declaring 'postgresql' twice in 'pragma.provider'"

    pytest.raises(ValueError, parse_entry_points, entry_points, WHEEL_NAME).match(f"^{re.escape(message)}$")


def test_provider_entry_point_naming_object_is_refused():
    """A provider entry point naming an object after a colon instead of a package is refused."""
    entry_points = {"pragma.provider": {"postgresql": "fubar_postgresql:Provider"}}
    message = (
        f"Wheel {WHEEL_NAME} has an invalid 'pragma.provider' entry point. "
        "Entry point 'postgresql' must name a package, not 'fubar_postgresql:Provider'. "
        """Declare it as [project.entry-points."pragma.provider"] <name> = "<package>"."""
    )

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        find_provider_entry_point(entry_points, WHEEL_NAME)


def test_module_is_in_package_only_under_its_dotted_name():
    """A submodule is in its package, while a module merely sharing the package's name as a prefix is not."""
    assert is_module_in_package("fubar_postgresql.resources", "fubar_postgresql")
    assert not is_module_in_package("fubar_postgresql_extra", "fubar_postgresql")


def test_entry_points_distribution_has_no_files_to_locate():
    """The distribution read from entry_points.txt alone refuses to locate any file."""
    with pytest.raises(FileNotFoundError):
        EntryPointsDistribution("").locate_file("METADATA")
