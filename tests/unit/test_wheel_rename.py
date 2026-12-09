"""Unit tests of renaming a provider wheel to its organization's distribution name."""

import io
import logging
import re
import zipfile
from collections.abc import Callable

import pytest

from pragma_sdk.exceptions import WheelExpansionLimitError
from pragma_sdk.wheel import READ_CHUNK_SIZE, DistInfoFiles, ExpansionBudget
from pragma_sdk.wheel_names import WheelNames
from pragma_sdk.wheel_rename import (
    WheelRename,
    build_wheel_rename,
    log_path_not_removed,
    write_renamed_wheel,
    write_renamed_wheel_within_budget,
)


WHEEL_NAME = "postgresql-1.0.0-py3-none-any.whl"
"""File name of the wheel being renamed."""

DIST_INFO_DIRECTORY = "postgresql-1.0.0.dist-info"
"""``.dist-info`` directory of the wheel being renamed."""

DATA_DIRECTORY = "postgresql-1.0.0.data"
"""``.data`` directory of the wheel being renamed."""

ORGANIZATION_SLUG = "fubar"
"""Slug of the organization publishing the wheel."""

RENAMED_NAMES = WheelNames(
    filename="fubar_postgresql-1.0.0-py3-none-any.whl",
    dist_info_directory="fubar_postgresql-1.0.0.dist-info",
    metadata_name="fubar-postgresql",
)
"""Names the renamed wheel carries."""

RENAMED_DATA_DIRECTORY = "fubar_postgresql-1.0.0.data"
"""``.data`` directory of the renamed wheel."""

METADATA = b"Metadata-Version: 2.4\nName: postgresql\nVersion: 1.0.0\n"
"""``METADATA`` of the wheel being renamed."""

RENAMED_METADATA = b"Metadata-Version: 2.4\nName: fubar-postgresql\nVersion: 1.0.0\n"
"""``METADATA`` of the renamed wheel."""

ENTRY_POINTS = b"[pragma.provider]\npostgresql = postgresql\n"
"""``entry_points.txt`` declaring the provider ``postgresql``."""

INIT_CONTENT = b"VALUE = 1\n"
"""Content of the provider package's ``__init__.py``."""

SCRIPT_CONTENT = b"#!python\nimport postgresql\n"
"""Content of the script the wheel installs from its ``.data`` directory."""

RENAME = WheelRename(source_dist_info_directory=DIST_INFO_DIRECTORY, names=RENAMED_NAMES, metadata=RENAMED_METADATA)
"""How the wheel is renamed."""

RENAMED_RECORD = (
    b"postgresql/__init__.py,sha256=4T34xEr13qHkEkA5ELmcxaSPLMv2imazN01quc75_GU,10\n"
    b"fubar_postgresql-1.0.0.data/scripts/postgresql-cli,sha256=QkEpk-Zx0LKrL7nIeXzzjAIhayHrOBxdgDQ7U_odAgc,27\n"
    b"fubar_postgresql-1.0.0.dist-info/METADATA,sha256=T9nj5vUAIzjx7QX2aNJSxVHh5RN8mM44qIFACvNauuA,60\n"
    b"fubar_postgresql-1.0.0.dist-info/entry_points.txt,sha256=h6UfJpgwPEkoUHPSjzuJla0jukFQhMX-2C8k1PeVOWg,42\n"
    b"fubar_postgresql-1.0.0.dist-info/RECORD,,\n"
)
"""``RECORD`` of the renamed wheel, digests computed independently of the code under test."""

LIMIT_BYTES = 2 * READ_CHUNK_SIZE
"""Limit of the budget the too-large tests write under, two read chunks so a member can pass it at its second chunk."""


def test_wheel_without_provider_entry_point_is_not_renamed():
    """A wheel declaring no pragma.provider entry point comes back without a rename."""
    dist_info_files = DistInfoFiles(directory=DIST_INFO_DIRECTORY, metadata=METADATA, entry_points=None)

    assert build_wheel_rename(dist_info_files, WHEEL_NAME, ORGANIZATION_SLUG) is None


def test_wheel_already_renamed_is_not_renamed():
    """A wheel already carrying its renamed names and normalized version comes back without a rename."""
    dist_info_files = DistInfoFiles(
        directory=RENAMED_NAMES.dist_info_directory, metadata=RENAMED_METADATA, entry_points=ENTRY_POINTS
    )

    assert build_wheel_rename(dist_info_files, RENAMED_NAMES.filename, ORGANIZATION_SLUG) is None


def test_wheel_rename_rewrites_only_distribution_headers():
    """A rename sets Name and the normalized Version, renames self-requirements, and keeps line endings and body."""
    metadata = (
        b"Metadata-Version: 2.4\r\nName: postgresql\r\nVersion: 01.0.0\r\nRequires-Dist: psycopg>=3\r\n"
        b"Requires-Dist: postgresql[tls]; extra == 'all'\r\n\r\nRequires-Dist: postgresql\r\n"
    )
    renamed_metadata = (
        b"Metadata-Version: 2.4\r\nName: fubar-postgresql\r\nVersion: 1.0.0\r\nRequires-Dist: psycopg>=3\r\n"
        b"Requires-Dist: fubar-postgresql[tls]; extra == 'all'\r\n\r\nRequires-Dist: postgresql\r\n"
    )
    dist_info_files = DistInfoFiles(directory=DIST_INFO_DIRECTORY, metadata=metadata, entry_points=ENTRY_POINTS)

    assert build_wheel_rename(dist_info_files, WHEEL_NAME, ORGANIZATION_SLUG) == WheelRename(
        source_dist_info_directory=DIST_INFO_DIRECTORY, names=RENAMED_NAMES, metadata=renamed_metadata
    )


def test_metadata_not_in_utf8_is_refused():
    """A METADATA that does not decode as UTF-8 is refused, caused by the decoding error."""
    metadata = b"Metadata-Version: 2.4\nName: postgresql\xff\nVersion: 1.0.0\n"
    dist_info_files = DistInfoFiles(directory=DIST_INFO_DIRECTORY, metadata=metadata, entry_points=ENTRY_POINTS)
    message = f"Wheel {WHEEL_NAME} has a METADATA that is not UTF-8; write it as UTF-8"

    error_info = pytest.raises(ValueError, build_wheel_rename, dist_info_files, WHEEL_NAME, ORGANIZATION_SLUG)

    error_info.match(f"^{re.escape(message)}$")
    assert isinstance(error_info.value.__cause__, UnicodeDecodeError)


def test_metadata_starting_with_byte_order_mark_is_refused():
    """A METADATA starting with a byte order mark is refused."""
    metadata = "﻿".encode() + METADATA
    dist_info_files = DistInfoFiles(directory=DIST_INFO_DIRECTORY, metadata=metadata, entry_points=ENTRY_POINTS)
    message = f"Wheel {WHEEL_NAME} has a METADATA starting with a byte order mark; write it without one"

    pytest.raises(ValueError, build_wheel_rename, dist_info_files, WHEEL_NAME, ORGANIZATION_SLUG).match(
        f"^{re.escape(message)}$"
    )


def test_metadata_with_two_name_headers_is_refused():
    """A METADATA header block holding two Name headers is refused."""
    metadata = b"Metadata-Version: 2.4\nName: postgresql\nname: fubar-postgresql\nVersion: 1.0.0\n"
    dist_info_files = DistInfoFiles(directory=DIST_INFO_DIRECTORY, metadata=metadata, entry_points=ENTRY_POINTS)
    message = f"Wheel {WHEEL_NAME} has 2 Name headers in METADATA; expected exactly one"

    pytest.raises(ValueError, build_wheel_rename, dist_info_files, WHEEL_NAME, ORGANIZATION_SLUG).match(
        f"^{re.escape(message)}$"
    )


def test_metadata_with_folded_name_header_is_refused():
    """A METADATA Name header continued on the next line is refused."""
    metadata = b"Metadata-Version: 2.4\nName: postgresql\n\t-extra\nVersion: 1.0.0\n"
    dist_info_files = DistInfoFiles(directory=DIST_INFO_DIRECTORY, metadata=metadata, entry_points=ENTRY_POINTS)
    message = f"Wheel {WHEEL_NAME} has an empty or folded Name header in METADATA; expected one line"

    pytest.raises(ValueError, build_wheel_rename, dist_info_files, WHEEL_NAME, ORGANIZATION_SLUG).match(
        f"^{re.escape(message)}$"
    )


def test_metadata_with_invalid_version_is_refused():
    """A METADATA whose Version is not a valid version is refused."""
    metadata = b"Metadata-Version: 2.4\nName: postgresql\nVersion: latest\n"
    dist_info_files = DistInfoFiles(directory=DIST_INFO_DIRECTORY, metadata=metadata, entry_points=ENTRY_POINTS)
    message = f"Wheel {WHEEL_NAME} has an invalid METADATA version: Invalid version: 'latest'"

    pytest.raises(ValueError, build_wheel_rename, dist_info_files, WHEEL_NAME, ORGANIZATION_SLUG).match(
        f"^{re.escape(message)}$"
    )


def test_renamed_wheel_keeps_members_under_renamed_directories(build_wheel: Callable[..., io.BytesIO]):
    """The renamed wheel renames its .dist-info and .data, drops directories and signatures, and ends with RECORD."""
    init_info = zipfile.ZipInfo("postgresql/__init__.py", date_time=(2024, 1, 2, 3, 4, 6))
    init_info.compress_type = zipfile.ZIP_DEFLATED
    init_info.external_attr = 0o755 << 16
    source_file = build_wheel([
        ("postgresql/", b""),
        (init_info, INIT_CONTENT),
        (f"{DATA_DIRECTORY}/scripts/postgresql-cli", SCRIPT_CONTENT),
        (f"{DIST_INFO_DIRECTORY}/METADATA", METADATA),
        (f"{DIST_INFO_DIRECTORY}/entry_points.txt", ENTRY_POINTS),
        (f"{DIST_INFO_DIRECTORY}/RECORD", b"postgresql/__init__.py,,\n"),
        (f"{DIST_INFO_DIRECTORY}/RECORD.jws", b"signature"),
    ])
    renamed_file = io.BytesIO()

    with zipfile.ZipFile(source_file) as source:
        write_renamed_wheel(source, WHEEL_NAME, RENAME, renamed_file)

    with zipfile.ZipFile(renamed_file) as renamed:
        names = renamed.namelist()
        init_content = renamed.read("postgresql/__init__.py")
        metadata = renamed.read(f"{RENAMED_NAMES.dist_info_directory}/METADATA")
        record = renamed.read(f"{RENAMED_NAMES.dist_info_directory}/RECORD")
        renamed_init_info = renamed.getinfo("postgresql/__init__.py")
        record_info = renamed.getinfo(f"{RENAMED_NAMES.dist_info_directory}/RECORD")

    assert names == [
        "postgresql/__init__.py",
        f"{RENAMED_DATA_DIRECTORY}/scripts/postgresql-cli",
        f"{RENAMED_NAMES.dist_info_directory}/METADATA",
        f"{RENAMED_NAMES.dist_info_directory}/entry_points.txt",
        f"{RENAMED_NAMES.dist_info_directory}/RECORD",
    ]
    assert (init_content, metadata, record) == (INIT_CONTENT, RENAMED_METADATA, RENAMED_RECORD)
    assert (renamed_init_info.date_time, renamed_init_info.compress_type, renamed_init_info.external_attr) == (
        (2024, 1, 2, 3, 4, 6),
        zipfile.ZIP_DEFLATED,
        0o755 << 16,
    )
    assert (record_info.date_time, record_info.compress_type, record_info.external_attr) == (
        (1980, 1, 1, 0, 0, 0),
        zipfile.ZIP_DEFLATED,
        0o644 << 16,
    )


def test_members_colliding_once_renamed_are_refused(build_wheel: Callable[..., io.BytesIO]):
    """A member already under the renamed .data directory collides with its source counterpart once renamed."""
    source_file = build_wheel([
        (f"{RENAMED_DATA_DIRECTORY}/scripts/postgresql-cli", SCRIPT_CONTENT),
        (f"{DATA_DIRECTORY}/scripts/postgresql-cli", SCRIPT_CONTENT),
    ])
    message = f"Wheel {WHEEL_NAME} has two members named {RENAMED_DATA_DIRECTORY}/scripts/postgresql-cli once renamed"

    with (
        zipfile.ZipFile(source_file) as source,
        pytest.raises(ValueError, match=f"^{re.escape(message)}$"),
    ):
        write_renamed_wheel(source, WHEEL_NAME, RENAME, io.BytesIO())


def test_renamed_metadata_past_limit_is_too_large(build_wheel: Callable[..., io.BytesIO]):
    """A renamed METADATA larger than the expansion limit is refused at that METADATA."""
    rename = WheelRename(
        source_dist_info_directory=DIST_INFO_DIRECTORY, names=RENAMED_NAMES, metadata=bytes(LIMIT_BYTES + 1)
    )

    with (
        zipfile.ZipFile(build_wheel([(f"{DIST_INFO_DIRECTORY}/METADATA", METADATA)])) as source,
        pytest.raises(WheelExpansionLimitError) as error_info,
    ):
        write_renamed_wheel_within_budget(source, WHEEL_NAME, rename, io.BytesIO(), ExpansionBudget(LIMIT_BYTES))

    assert error_info.value.member_name == f"{RENAMED_NAMES.dist_info_directory}/METADATA"


def test_renamed_record_passing_limit_is_too_large(build_wheel: Callable[..., io.BytesIO]):
    """A RECORD that takes the renamed wheel past the expansion limit is refused at that RECORD."""
    rename = WheelRename(
        source_dist_info_directory=DIST_INFO_DIRECTORY, names=RENAMED_NAMES, metadata=bytes(LIMIT_BYTES)
    )

    with (
        zipfile.ZipFile(build_wheel([(f"{DIST_INFO_DIRECTORY}/METADATA", METADATA)])) as source,
        pytest.raises(WheelExpansionLimitError) as error_info,
    ):
        write_renamed_wheel_within_budget(source, WHEEL_NAME, rename, io.BytesIO(), ExpansionBudget(LIMIT_BYTES))

    assert error_info.value.member_name == f"{RENAMED_NAMES.dist_info_directory}/RECORD"


def test_member_passing_limit_after_first_chunk_is_too_large(build_wheel: Callable[..., io.BytesIO]):
    """A member whose second chunk takes the renamed wheel past the expansion limit is refused at that member."""
    rename = WheelRename(
        source_dist_info_directory=DIST_INFO_DIRECTORY,
        names=RENAMED_NAMES,
        metadata=bytes(LIMIT_BYTES - READ_CHUNK_SIZE),
    )
    source_file = build_wheel([
        (f"{DIST_INFO_DIRECTORY}/METADATA", METADATA),
        ("postgresql/data.bin", bytes(READ_CHUNK_SIZE + 1)),
    ])

    with zipfile.ZipFile(source_file) as source, pytest.raises(WheelExpansionLimitError) as error_info:
        write_renamed_wheel_within_budget(source, WHEEL_NAME, rename, io.BytesIO(), ExpansionBudget(LIMIT_BYTES))

    assert error_info.value.member_name == "postgresql/data.bin"


def test_member_unreadable_from_start_is_not_written(build_wheel: Callable[..., io.BytesIO]):
    """A member whose first chunk cannot be read is refused before anything is written for it."""
    init_info = zipfile.ZipInfo("postgresql/__init__.py")
    init_info.compress_type = zipfile.ZIP_BZIP2
    source_file = build_wheel([(f"{DIST_INFO_DIRECTORY}/METADATA", METADATA), (init_info, INIT_CONTENT)])
    renamed_file = io.BytesIO()
    message = (
        f"Wheel {WHEEL_NAME} has an unreadable postgresql/__init__.py: compression method 12 is not stored or deflate"
    )

    with (
        zipfile.ZipFile(source_file) as source,
        pytest.raises(zipfile.BadZipFile, match=f"^{re.escape(message)}$"),
    ):
        write_renamed_wheel(source, WHEEL_NAME, RENAME, renamed_file)

    with zipfile.ZipFile(renamed_file) as renamed:
        assert renamed.namelist() == [f"{RENAMED_NAMES.dist_info_directory}/METADATA"]


def test_path_not_removed_is_logged_as_warning(caplog: pytest.LogCaptureFixture):
    """A path left in place is logged as a warning naming the path and the error, in its message and its extras."""
    error = PermissionError(13, "Permission denied")

    log_path_not_removed(
        logging.getLogger("test_wheel_rename"), "rename_partial_file_not_removed", "/wheels/.rename-0.partial", error
    )

    [record] = caplog.records
    assert record.levelno == logging.WARNING
    assert record.getMessage() == (
        "rename_partial_file_not_removed path=/wheels/.rename-0.partial "
        "error_type=PermissionError error=[Errno 13] Permission denied"
    )
    assert {name: vars(record)[name] for name in ("path", "error_type", "error")} == {
        "path": "/wheels/.rename-0.partial",
        "error_type": "PermissionError",
        "error": "[Errno 13] Permission denied",
    }
