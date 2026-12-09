"""Unit tests of the bounded read of a provider wheel archive."""

import io
import re
import zipfile
from collections.abc import Callable

import pytest

from pragma_sdk.wheel import (
    MAXIMUM_WHEEL_BYTES,
    DistInfoFiles,
    ExpansionBudget,
    open_wheel_archive,
    read_archive_member_within_budget,
    read_dist_info_files,
)
from pragma_sdk.wheel_central_directory import END_RECORD, END_RECORD_CENTRAL_DIRECTORY_SIZE_FIELD


WHEEL_NAME = "postgresql-1.0.0-py3-none-any.whl"
"""File name of the wheel every test reads."""

DIST_INFO_DIRECTORY = "postgresql-1.0.0.dist-info"
"""``.dist-info`` directory of the wheel."""

METADATA_PATH = f"{DIST_INFO_DIRECTORY}/METADATA"
"""Archive path of the wheel's ``METADATA``."""

ENTRY_POINTS_PATH = f"{DIST_INFO_DIRECTORY}/entry_points.txt"
"""Archive path of the wheel's ``entry_points.txt``."""

METADATA = b"Metadata-Version: 2.4\nName: postgresql\nVersion: 1.0.0\n"
"""``METADATA`` of the wheel."""

ENTRY_POINTS = b"[pragma.provider]\npostgresql = postgresql\n"
"""``entry_points.txt`` of the wheel."""

LOCAL_HEADER_BYTES = 30
"""Size of a zip local file header before the member's name."""


def test_wheel_without_entry_points_is_read_without_them(build_wheel: Callable[..., io.BytesIO]):
    """A wheel without entry_points.txt is read with its METADATA and no entry points."""
    with open_wheel_archive(build_wheel([(METADATA_PATH, METADATA)]), WHEEL_NAME) as archive:
        dist_info_files = read_dist_info_files(archive, WHEEL_NAME, ExpansionBudget(MAXIMUM_WHEEL_BYTES))

    assert dist_info_files == DistInfoFiles(directory=DIST_INFO_DIRECTORY, metadata=METADATA, entry_points=None)


def test_wheel_with_two_dist_info_directories_is_refused(build_wheel: Callable[..., io.BytesIO]):
    """A wheel with two top-level .dist-info directories has no single one to be declared by."""
    wheel_file = build_wheel([(METADATA_PATH, METADATA), ("postgresql-2.0.0.dist-info/METADATA", METADATA)])
    message = (
        f"Wheel {WHEEL_NAME} has no single top-level .dist-info directory, "
        "found ['postgresql-1.0.0.dist-info', 'postgresql-2.0.0.dist-info']"
    )

    with open_wheel_archive(wheel_file, WHEEL_NAME) as archive, pytest.raises(ValueError, match=re.escape(message)):
        read_dist_info_files(archive, WHEEL_NAME, ExpansionBudget(MAXIMUM_WHEEL_BYTES))


def test_wheel_without_metadata_is_refused(build_wheel: Callable[..., io.BytesIO]):
    """A wheel whose .dist-info directory holds no METADATA is refused."""
    wheel_file = build_wheel([(ENTRY_POINTS_PATH, ENTRY_POINTS)])

    with (
        open_wheel_archive(wheel_file, WHEEL_NAME) as archive,
        pytest.raises(ValueError, match=re.escape(f"Wheel {WHEEL_NAME} has no {METADATA_PATH}")),
    ):
        read_dist_info_files(archive, WHEEL_NAME, ExpansionBudget(MAXIMUM_WHEEL_BYTES))


def test_member_missing_from_archive_is_unreadable(build_wheel: Callable[..., io.BytesIO]):
    """Reading a member name the archive does not hold is refused as unreadable, from the lookup's KeyError."""
    with (
        open_wheel_archive(build_wheel([(METADATA_PATH, METADATA)]), WHEEL_NAME) as archive,
        pytest.raises(
            zipfile.BadZipFile,
            match=re.escape(f"Wheel {WHEEL_NAME} has an unreadable {DIST_INFO_DIRECTORY}/RECORD: "),
        ) as error_info,
    ):
        read_archive_member_within_budget(
            archive, WHEEL_NAME, f"{DIST_INFO_DIRECTORY}/RECORD", ExpansionBudget(MAXIMUM_WHEEL_BYTES)
        )

    assert isinstance(error_info.value.__cause__, KeyError)


def test_member_compressed_with_bzip2_is_unreadable(build_wheel: Callable[..., io.BytesIO]):
    """An entry_points.txt compressed with a method other than stored or deflate is refused before decompressing."""
    entry_points_info = zipfile.ZipInfo(ENTRY_POINTS_PATH)
    entry_points_info.compress_type = zipfile.ZIP_BZIP2
    wheel_file = build_wheel([(METADATA_PATH, METADATA), (entry_points_info, ENTRY_POINTS)])
    message = (
        f"Wheel {WHEEL_NAME} has an unreadable {ENTRY_POINTS_PATH}: compression method 12 is not stored or deflate"
    )

    with (
        open_wheel_archive(wheel_file, WHEEL_NAME) as archive,
        pytest.raises(zipfile.BadZipFile, match=f"^{re.escape(message)}$"),
    ):
        read_dist_info_files(archive, WHEEL_NAME, ExpansionBudget(MAXIMUM_WHEEL_BYTES))


def test_member_with_damaged_header_is_unreadable(build_wheel: Callable[..., io.BytesIO]):
    """A member whose local header is damaged cannot be opened and is refused as unreadable."""
    wheel_file = build_wheel([(METADATA_PATH, METADATA)])
    wheel_file.write(b"PK\x00\x00")
    wheel_file.seek(0)
    message = f"Wheel {WHEEL_NAME} has an unreadable {METADATA_PATH}: Bad magic number for file header"

    with (
        open_wheel_archive(wheel_file, WHEEL_NAME) as archive,
        pytest.raises(zipfile.BadZipFile, match=f"^{re.escape(message)}$"),
    ):
        read_dist_info_files(archive, WHEEL_NAME, ExpansionBudget(MAXIMUM_WHEEL_BYTES))


def test_member_failing_its_crc_is_unreadable(build_wheel: Callable[..., io.BytesIO]):
    """A member whose content no longer matches its CRC-32 is refused as unreadable while it is read."""
    wheel_file = build_wheel([(METADATA_PATH, METADATA)])
    wheel_file.seek(LOCAL_HEADER_BYTES + len(METADATA_PATH))
    wheel_file.write(b"X")
    wheel_file.seek(0)
    message = f"Wheel {WHEEL_NAME} has an unreadable {METADATA_PATH}: Bad CRC-32 for file '{METADATA_PATH}'"

    with (
        open_wheel_archive(wheel_file, WHEEL_NAME) as archive,
        pytest.raises(zipfile.BadZipFile, match=f"^{re.escape(message)}$"),
    ):
        read_dist_info_files(archive, WHEEL_NAME, ExpansionBudget(MAXIMUM_WHEEL_BYTES))


def test_wheel_file_failing_to_read_is_unreadable_from_its_os_error(build_wheel: Callable[..., io.BytesIO]):
    """A wheel file whose reads fail with an OSError is not a readable zip archive, caused by that OSError."""
    message = f"Wheel {WHEEL_NAME} is not a readable zip archive: read"

    with (
        io.BufferedWriter(build_wheel([(METADATA_PATH, METADATA)])) as wheel_file,
        pytest.raises(zipfile.BadZipFile, match=f"^{re.escape(message)}$") as error_info,
    ):
        open_wheel_archive(wheel_file, WHEEL_NAME)

    assert isinstance(error_info.value.__cause__, io.UnsupportedOperation)


def test_wheel_with_damaged_central_directory_is_unreadable(build_wheel: Callable[..., io.BytesIO]):
    """A central directory zipfile cannot read makes the wheel unreadable, caused by zipfile's own error."""
    wheel_file = build_wheel([(METADATA_PATH, METADATA)])
    end_record = list(END_RECORD.unpack(wheel_file.getvalue()[-END_RECORD.size :]))
    end_record[END_RECORD_CENTRAL_DIRECTORY_SIZE_FIELD] += 1000
    wheel_file.seek(-END_RECORD.size, io.SEEK_END)
    wheel_file.write(END_RECORD.pack(*end_record))
    wheel_file.seek(0)
    message = f"Wheel {WHEEL_NAME} is not a readable zip archive: Bad offset for central directory"

    with pytest.raises(zipfile.BadZipFile, match=f"^{re.escape(message)}$") as error_info:
        open_wheel_archive(wheel_file, WHEEL_NAME)

    assert type(error_info.value.__cause__) is zipfile.BadZipFile
