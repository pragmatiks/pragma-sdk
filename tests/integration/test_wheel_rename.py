"""Integration tests of renaming a provider wheel file on disk to its organization's distribution name."""

import re
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from pragma_sdk.exceptions import RenamedWheelWriteError
from pragma_sdk.wheel_rename import rename_provider_wheel


WHEEL_NAME = "postgresql-1.0.0-py3-none-any.whl"
"""File name of the wheel being renamed."""

RENAMED_WHEEL_NAME = "fubar_postgresql-1.0.0-py3-none-any.whl"
"""File name of the renamed wheel."""

ORGANIZATION_SLUG = "fubar"
"""Slug of the organization publishing the wheel."""

METADATA = b"Metadata-Version: 2.4\nName: postgresql\nVersion: 1.0.0\n"
"""``METADATA`` of the wheel being renamed."""

RENAMED_METADATA = b"Metadata-Version: 2.4\nName: fubar-postgresql\nVersion: 1.0.0\n"
"""``METADATA`` of the renamed wheel."""

ENTRY_POINTS = b"[pragma.provider]\npostgresql = postgresql\n"
"""``entry_points.txt`` declaring the provider ``postgresql``."""

DIST_INFO_MEMBERS = (
    ("postgresql-1.0.0.dist-info/METADATA", METADATA),
    ("postgresql-1.0.0.dist-info/entry_points.txt", ENTRY_POINTS),
)
"""The ``.dist-info`` members of the wheel being renamed."""

type WheelWriter = Callable[[Path, Sequence[tuple[str, bytes]]], Path]
"""The ``wheel_writer`` fixture's writer."""


def test_wheel_renamed_into_destination_replaces_file_there(tmp_path: Path, wheel_writer: WheelWriter):
    """The renamed wheel replaces any file under its filename in the destination and leaves no working file."""
    wheel_path = wheel_writer(tmp_path / WHEEL_NAME, [("postgresql/__init__.py", b""), *DIST_INFO_MEMBERS])
    destination = tmp_path / "renamed"
    destination.mkdir()
    (destination / RENAMED_WHEEL_NAME).write_bytes(b"previous")

    renamed_path = rename_provider_wheel(wheel_path, ORGANIZATION_SLUG, destination)

    with zipfile.ZipFile(renamed_path) as renamed:
        metadata = renamed.read("fubar_postgresql-1.0.0.dist-info/METADATA")

    assert renamed_path == destination / RENAMED_WHEEL_NAME
    assert [path.name for path in destination.iterdir()] == [RENAMED_WHEEL_NAME]
    assert metadata == RENAMED_METADATA


def test_wheel_already_renamed_comes_back_unchanged(tmp_path: Path, wheel_writer: WheelWriter):
    """A wheel already carrying its renamed names comes back as its own path, nothing written."""
    wheel_path = wheel_writer(
        tmp_path / RENAMED_WHEEL_NAME,
        [
            ("fubar_postgresql-1.0.0.dist-info/METADATA", RENAMED_METADATA),
            ("fubar_postgresql-1.0.0.dist-info/entry_points.txt", ENTRY_POINTS),
        ],
    )
    destination = tmp_path / "renamed"
    destination.mkdir()

    assert rename_provider_wheel(wheel_path, ORGANIZATION_SLUG, destination) == wheel_path
    assert list(destination.iterdir()) == []


def test_renamed_wheel_overwriting_its_source_is_refused(tmp_path: Path, wheel_writer: WheelWriter):
    """A wheel whose renamed path is its own file is refused, its file left untouched."""
    wheel_path = wheel_writer(tmp_path / RENAMED_WHEEL_NAME, DIST_INFO_MEMBERS)
    wheel_content = wheel_path.read_bytes()
    message = f"Wheel {RENAMED_WHEEL_NAME} would be overwritten by its renamed wheel; rename it elsewhere"

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        rename_provider_wheel(wheel_path, ORGANIZATION_SLUG, tmp_path)

    assert wheel_path.read_bytes() == wheel_content


def test_destination_that_is_not_directory_fails_write(tmp_path: Path, wheel_writer: WheelWriter):
    """A destination that is a regular file fails the write before anything is written, from its OSError."""
    wheel_path = wheel_writer(tmp_path / WHEEL_NAME, DIST_INFO_MEMBERS)
    destination = tmp_path / "renamed"
    destination.write_bytes(b"")

    with pytest.raises(RenamedWheelWriteError) as error_info:
        rename_provider_wheel(wheel_path, ORGANIZATION_SLUG, destination)

    assert error_info.value.reason == "Not a directory"
    assert isinstance(error_info.value.__cause__, NotADirectoryError)


def test_renamed_path_held_by_directory_fails_write(tmp_path: Path, wheel_writer: WheelWriter):
    """A directory under the renamed filename fails placing the wheel, keeping the directory and no working file."""
    wheel_path = wheel_writer(tmp_path / WHEEL_NAME, DIST_INFO_MEMBERS)
    destination = tmp_path / "renamed"
    (destination / RENAMED_WHEEL_NAME).mkdir(parents=True)

    with pytest.raises(RenamedWheelWriteError) as error_info:
        rename_provider_wheel(wheel_path, ORGANIZATION_SLUG, destination)

    assert error_info.value.reason == "Is a directory"
    assert isinstance(error_info.value.__cause__, IsADirectoryError)
    assert [path.name for path in destination.iterdir()] == [RENAMED_WHEEL_NAME]
    assert (destination / RENAMED_WHEEL_NAME).is_dir()


def test_rename_refused_while_writing_leaves_destination_as_it_was(tmp_path: Path, wheel_writer: WheelWriter):
    """A rename refused while writing keeps the file under the renamed filename and leaves no working file."""
    wheel_path = wheel_writer(
        tmp_path / WHEEL_NAME,
        [
            ("fubar_postgresql-1.0.0.data/scripts/postgresql-cli", b"#!python\n"),
            ("postgresql-1.0.0.data/scripts/postgresql-cli", b"#!python\n"),
            *DIST_INFO_MEMBERS,
        ],
    )
    destination = tmp_path / "renamed"
    destination.mkdir()
    (destination / RENAMED_WHEEL_NAME).write_bytes(b"previous")
    message = (
        f"Wheel {WHEEL_NAME} has two members named fubar_postgresql-1.0.0.data/scripts/postgresql-cli once renamed"
    )

    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        rename_provider_wheel(wheel_path, ORGANIZATION_SLUG, destination)

    assert [path.name for path in destination.iterdir()] == [RENAMED_WHEEL_NAME]
    assert (destination / RENAMED_WHEEL_NAME).read_bytes() == b"previous"
