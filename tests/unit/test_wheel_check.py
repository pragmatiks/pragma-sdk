"""Unit tests of the whole-wheel refusal read against a declared ``.dist-info``."""

import hashlib
import io
import zipfile
from collections.abc import Callable

from pragma_sdk.exceptions import WheelExpansionLimitError
from pragma_sdk.wheel import ExpansionBudget
from pragma_sdk.wheel_check import (
    DistInfoRefusal,
    DistInfoRefusalReason,
    compute_dist_info_sha256,
    read_dist_info_refusal_within_budget,
    read_wheel_refusal,
    read_wheel_refusal_within_budget,
)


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

DIST_INFO_SHA256 = hashlib.sha256(
    len(METADATA).to_bytes(8, "big") + METADATA + len(ENTRY_POINTS).to_bytes(8, "big") + ENTRY_POINTS
).hexdigest()
"""Digest of the wheel's ``METADATA`` and ``entry_points.txt``, each preceded by its length as 8 big-endian bytes."""

DIST_INFO_MEMBERS = ((METADATA_PATH, METADATA), (ENTRY_POINTS_PATH, ENTRY_POINTS))
"""The wheel's ``.dist-info`` members with their contents."""

LIMIT_BYTES = 1024 * 1024
"""Limit of the budget the too-large tests read under, the smallest the refusal message names in whole MiB."""


def test_wheel_matching_its_declaration_is_accepted(build_wheel: Callable[..., io.BytesIO]):
    """A wheel whose .dist-info matches its declaration is not refused, and is left at its start."""
    wheel_file = build_wheel([("postgresql/__init__.py", b"VALUE = 1\n"), *DIST_INFO_MEMBERS], zipfile.ZIP_DEFLATED)

    assert read_wheel_refusal(wheel_file, WHEEL_NAME, DIST_INFO_DIRECTORY, DIST_INFO_SHA256) is None
    assert wheel_file.tell() == 0


def test_wheel_with_another_dist_info_directory_is_refused(build_wheel: Callable[..., io.BytesIO]):
    """A wheel whose .dist-info directory differs from its declaration is refused, naming its own directory."""
    wheel_file = build_wheel(DIST_INFO_MEMBERS)

    assert read_wheel_refusal(wheel_file, WHEEL_NAME, "postgresql-2.0.0.dist-info", DIST_INFO_SHA256) == (
        DistInfoRefusal(reason=DistInfoRefusalReason.DIRECTORY_MISMATCH, dist_info_directory=DIST_INFO_DIRECTORY)
    )


def test_wheel_with_other_dist_info_files_is_refused(build_wheel: Callable[..., io.BytesIO]):
    """A wheel whose .dist-info files differ from their declared digest is refused, naming its own digest."""
    wheel_file = build_wheel(DIST_INFO_MEMBERS)
    declared_sha256 = hashlib.sha256(b"declared").hexdigest()

    assert read_wheel_refusal(wheel_file, WHEEL_NAME, DIST_INFO_DIRECTORY, declared_sha256) == DistInfoRefusal(
        reason=DistInfoRefusalReason.SHA256_MISMATCH,
        dist_info_directory=DIST_INFO_DIRECTORY,
        dist_info_sha256=DIST_INFO_SHA256,
    )


def test_wheel_expanding_past_limit_together_is_too_large(build_wheel: Callable[..., io.BytesIO]):
    """Members that together decompress past the limit make the wheel too large, at the member passing it."""
    half_limit = bytes(LIMIT_BYTES // 2 + 1)
    wheel_file = build_wheel([
        *DIST_INFO_MEMBERS,
        ("postgresql/first.bin", half_limit),
        ("postgresql/second.bin", half_limit),
    ])

    refusal = read_wheel_refusal_within_budget(
        wheel_file, WHEEL_NAME, DIST_INFO_DIRECTORY, DIST_INFO_SHA256, ExpansionBudget(LIMIT_BYTES)
    )

    assert refusal is not None
    assert refusal.reason == DistInfoRefusalReason.WHEEL_TOO_LARGE
    assert isinstance(refusal.error, WheelExpansionLimitError)
    assert refusal.error.member_name == "postgresql/second.bin"
    assert str(refusal.error) == "The wheel expands to more than 1 MiB. Reduce its size and publish it again."


def test_wheel_with_member_compressed_with_bzip2_is_unreadable(build_wheel: Callable[..., io.BytesIO]):
    """A package member the expansion pass cannot decompress makes the wheel unreadable."""
    member_info = zipfile.ZipInfo("postgresql/__init__.py")
    member_info.compress_type = zipfile.ZIP_BZIP2
    wheel_file = build_wheel([*DIST_INFO_MEMBERS, (member_info, b"VALUE = 1\n")])

    refusal = read_wheel_refusal(wheel_file, WHEEL_NAME, DIST_INFO_DIRECTORY, DIST_INFO_SHA256)

    assert refusal is not None
    assert refusal.reason == DistInfoRefusalReason.WHEEL_UNREADABLE
    assert str(refusal.error) == (
        f"Wheel {WHEEL_NAME} has an unreadable postgresql/__init__.py: compression method 12 is not stored or deflate"
    )


def test_wheel_with_repeated_member_name_is_unreadable(build_wheel: Callable[..., io.BytesIO]):
    """A wheel holding two members under one name is refused as unreadable."""
    wheel_file = build_wheel([*DIST_INFO_MEMBERS, (METADATA_PATH, METADATA)])

    refusal = read_wheel_refusal(wheel_file, WHEEL_NAME, DIST_INFO_DIRECTORY, DIST_INFO_SHA256)

    assert refusal is not None
    assert refusal.reason == DistInfoRefusalReason.WHEEL_UNREADABLE
    assert str(refusal.error) == f"Wheel {WHEEL_NAME} has more than one member named {METADATA_PATH}"


def test_dist_info_files_expanding_past_limit_are_too_large(build_wheel: Callable[..., io.BytesIO]):
    """A .dist-info whose files decompress past their own budget is refused as too large."""
    wheel_file = build_wheel([(METADATA_PATH, bytes(LIMIT_BYTES + 1))])

    with zipfile.ZipFile(wheel_file) as archive:
        refusal = read_dist_info_refusal_within_budget(
            archive, WHEEL_NAME, DIST_INFO_DIRECTORY, DIST_INFO_SHA256, ExpansionBudget(LIMIT_BYTES)
        )

    assert refusal is not None
    assert refusal.reason == DistInfoRefusalReason.WHEEL_TOO_LARGE
    assert isinstance(refusal.error, WheelExpansionLimitError)
    assert refusal.error.member_name == METADATA_PATH


def test_dist_info_digest_without_entry_points_covers_metadata_alone():
    """A wheel without entry_points.txt is digested over its length-prefixed METADATA alone."""
    expected_sha256 = hashlib.sha256(len(METADATA).to_bytes(8, "big") + METADATA).hexdigest()

    assert compute_dist_info_sha256(METADATA, None) == expected_sha256
