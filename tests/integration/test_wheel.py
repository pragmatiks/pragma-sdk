"""Integration tests of the bounded wheel read against wheel files on disk."""

import hashlib
import re
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from pragma_sdk.wheel import read_wheel_declaration
from pragma_sdk.wheel_central_directory import END_RECORD


METADATA = b"Metadata-Version: 2.4\nName: fubar-postgresql\nVersion: 1.0.0\n"
"""``METADATA`` of the wheel written to disk."""

WHEEL_NAME = "fubar_postgresql-1.0.0-py3-none-any.whl"
"""File name of the wheel written to disk."""

METADATA_PATH = "fubar_postgresql-1.0.0.dist-info/METADATA"
"""Path of ``METADATA`` in the wheel."""

END_RECORD_CENTRAL_DIRECTORY_OFFSET_FIELD = 6
"""Index of the central directory offset among the end record's fields."""

type WheelWriter = Callable[[Path, Sequence[tuple[str, bytes]]], Path]
"""The ``wheel_writer`` fixture's writer."""


def test_wheel_on_disk_is_declared_by_its_dist_info_files(tmp_path: Path, wheel_writer: WheelWriter):
    """A wheel file on disk without entry points is declared by its filename, digest, size, .dist-info and METADATA."""
    wheel_path = wheel_writer(tmp_path / WHEEL_NAME, [("fubar_postgresql/__init__.py", b""), (METADATA_PATH, METADATA)])

    declaration = read_wheel_declaration(wheel_path, changelog="First release.")

    assert declaration.wheel_filename == wheel_path.name
    assert declaration.wheel_sha256 == hashlib.sha256(wheel_path.read_bytes()).hexdigest()
    assert declaration.wheel_size == wheel_path.stat().st_size
    assert declaration.dist_info_directory == "fubar_postgresql-1.0.0.dist-info"
    assert declaration.metadata == METADATA
    assert declaration.entry_points is None
    assert declaration.changelog == "First release."


def test_member_header_before_file_start_is_unreadable_without_read_failure(tmp_path: Path, wheel_writer: WheelWriter):
    """A member whose damaged records put its header before the file's start is unreadable, not a read failure."""
    wheel_path = wheel_writer(tmp_path / WHEEL_NAME, [(METADATA_PATH, METADATA)])
    content = bytearray(wheel_path.read_bytes())
    end_record = list(END_RECORD.unpack(content[-END_RECORD.size :]))
    end_record[END_RECORD_CENTRAL_DIRECTORY_OFFSET_FIELD] += 1000
    content[-END_RECORD.size :] = END_RECORD.pack(*end_record)
    wheel_path.write_bytes(content)
    message = f"Wheel {WHEEL_NAME} has an unreadable {METADATA_PATH}: [Errno 22] Invalid argument"

    with pytest.raises(zipfile.BadZipFile, match=f"^{re.escape(message)}$") as error_info:
        read_wheel_declaration(wheel_path)

    assert error_info.value.__cause__ is None
