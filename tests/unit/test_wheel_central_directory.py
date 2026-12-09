"""Unit tests of bounding a wheel's zip central directory from its end records."""

import io
import re
import zipfile
from collections.abc import Callable

import pytest

from pragma_sdk.exceptions import WheelCentralDirectoryRefusedError
from pragma_sdk.wheel_central_directory import (
    END_RECORD,
    MAXIMUM_CENTRAL_DIRECTORY_BYTES,
    ZIP64_END_RECORD,
    ZIP64_LOCATOR,
    read_central_directory_size,
    require_bounded_central_directory,
)


WHEEL_NAME = "postgresql-1.0.0-py3-none-any.whl"
"""File name of the wheel every test reads."""

ZIP64_FILE_SIZE = ZIP64_END_RECORD.size + ZIP64_LOCATOR.size + END_RECORD.size
"""Size of an archive holding only a zip64 end record, its locator and the end record, in that order."""


def test_file_shorter_than_end_record_is_unreadable():
    """A file shorter than an end record is not a readable zip archive."""
    with pytest.raises(zipfile.BadZipFile, match=f"^Wheel {WHEEL_NAME} is not a readable zip archive$"):
        read_central_directory_size(io.BytesIO(b"PK\x05\x06"), WHEEL_NAME)


def test_file_without_end_record_is_unreadable():
    """A file holding no end record signature is not a readable zip archive."""
    with pytest.raises(zipfile.BadZipFile, match=f"^Wheel {WHEEL_NAME} is not a readable zip archive$"):
        read_central_directory_size(io.BytesIO(bytes(100)), WHEEL_NAME)


def test_end_record_followed_by_comment_states_central_directory_size():
    """An end record followed by a comment is found before the comment, stating one 46-byte entry plus its name."""
    archive_file = io.BytesIO()

    with zipfile.ZipFile(archive_file, "w") as archive:
        archive.writestr("a", b"")
        archive.comment = b"comment"

    assert read_central_directory_size(archive_file, WHEEL_NAME) == 46 + len("a")


def test_central_directory_past_bound_is_refused(build_end_record: Callable[[int], bytes]):
    """An end record stating a central directory past the bound refuses the wheel before any member is listed."""
    oversized_bytes = MAXIMUM_CENTRAL_DIRECTORY_BYTES + 1

    with pytest.raises(
        WheelCentralDirectoryRefusedError,
        match=f"^Wheel {WHEEL_NAME} has a {oversized_bytes}-byte central directory, past 1048576 bytes$",
    ):
        require_bounded_central_directory(io.BytesIO(build_end_record(oversized_bytes)), WHEEL_NAME)


def test_zip64_end_record_states_central_directory_size(build_zip64_archive: Callable[..., io.BytesIO]):
    """The zip64 end record right before its locator states the central directory size in place of the end record."""
    assert read_central_directory_size(build_zip64_archive(), WHEEL_NAME) == 10


def test_zip64_locator_without_zip64_end_record_keeps_end_record_size(build_zip64_archive: Callable[..., io.BytesIO]):
    """A zip64 locator with no zip64 end record before it leaves the end record's size."""
    archive_file = build_zip64_archive(record_signature=b"PK\x00\x00")

    assert read_central_directory_size(archive_file, WHEEL_NAME) == 0xFFFFFFFF


def test_archive_spanning_several_disks_is_refused(build_zip64_archive: Callable[..., io.BytesIO]):
    """A zip64 locator stating several disks refuses the wheel."""
    with pytest.raises(WheelCentralDirectoryRefusedError, match=f"^Wheel {WHEEL_NAME} spans several disks$"):
        read_central_directory_size(build_zip64_archive(locator_disk_count=2), WHEEL_NAME)


def test_zip64_locator_pointing_elsewhere_is_refused(build_zip64_archive: Callable[..., io.BytesIO]):
    """A zip64 locator pointing elsewhere than the zip64 end record right before it refuses the wheel."""
    message = f"Wheel {WHEEL_NAME} has a zip64 locator that does not point at the zip64 end record before it"

    with pytest.raises(WheelCentralDirectoryRefusedError, match=f"^{re.escape(message)}$"):
        read_central_directory_size(build_zip64_archive(locator_record_offset=4), WHEEL_NAME)


def test_zip64_central_directory_past_file_end_is_refused(build_zip64_archive: Callable[..., io.BytesIO]):
    """A zip64 end record stating a central directory past the end of the file refuses the wheel."""
    message = f"Wheel {WHEEL_NAME} has a zip64 central directory past the end of the file"

    with pytest.raises(WheelCentralDirectoryRefusedError, match=f"^{re.escape(message)}$"):
        read_central_directory_size(build_zip64_archive(central_directory_size=ZIP64_FILE_SIZE + 1), WHEEL_NAME)
