"""Whole-wheel refusal read: central directory bound, expansion pass, then ``.dist-info`` against its declaration."""

from __future__ import annotations

import collections
import hashlib
import zipfile
from dataclasses import dataclass
from enum import StrEnum
from typing import BinaryIO

from pragma_sdk.exceptions import WheelExpansionLimitError
from pragma_sdk.wheel import (
    MAXIMUM_WHEEL_BYTES,
    ExpansionBudget,
    open_wheel_archive,
    read_dist_info_files,
    stream_archive_member_within_budget,
)


class DistInfoRefusalReason(StrEnum):
    """Why a wheel's ``.dist-info`` is refused against the one it was declared with."""

    DIRECTORY_MISMATCH = "dist_info_directory_mismatch"
    SHA256_MISMATCH = "dist_info_sha256_mismatch"
    WHEEL_TOO_LARGE = "wheel_too_large"
    WHEEL_UNREADABLE = "wheel_unreadable"


@dataclass(frozen=True)
class DistInfoRefusal:
    """A refused wheel's ``.dist-info``: the reason, and what the wheel itself carried.

    Attributes:
        reason: Why it is refused.
        dist_info_directory: The wheel's own ``.dist-info`` directory name,
            or ``None`` when its files could not be read.
        dist_info_sha256: The digest of the wheel's own ``.dist-info``
            files, or ``None`` unless the reason is
            ``dist_info_sha256_mismatch``.
        error: What reading the files raised, or ``None`` when they were read.
    """

    reason: DistInfoRefusalReason
    dist_info_directory: str | None = None
    dist_info_sha256: str | None = None
    error: Exception | None = None


def read_wheel_refusal(
    wheel_file: BinaryIO,
    wheel_name: str,
    declared_dist_info_directory: str,
    declared_dist_info_sha256: str,
) -> DistInfoRefusal | None:
    """Read why a whole wheel is refused against the ``.dist-info`` directory and digest it was declared with.

    The wheel is opened with :func:`~pragma_sdk.wheel.open_wheel_archive`,
    which bounds its central directory; every member is then decompressed
    under one :data:`~pragma_sdk.wheel.MAXIMUM_WHEEL_BYTES` budget, and the
    ``.dist-info`` is compared as :func:`read_dist_info_refusal` describes.
    Nothing is raised for the wheel's content: a wheel expanding past the
    budget is ``wheel_too_large``; a refused central directory, a damaged
    archive or member, an unsupported compression method, or a member the
    expansion pass refuses with a ``ValueError`` is ``wheel_unreadable``,
    as :func:`read_dist_info_refusal` treats them.

    Args:
        wheel_file: The wheel file, opened in binary mode and seekable. It
            is left at its start on every return.
        wheel_name: The wheel's file name, for error messages.
        declared_dist_info_directory: Declared ``.dist-info`` directory name.
        declared_dist_info_sha256: Declared digest, as
            :func:`compute_dist_info_sha256` computes it.

    Returns:
        Why the wheel is refused, or ``None`` when it stays within the limits
        and its ``.dist-info`` matches the declaration.
    """
    return read_wheel_refusal_within_budget(
        wheel_file,
        wheel_name,
        declared_dist_info_directory,
        declared_dist_info_sha256,
        ExpansionBudget(MAXIMUM_WHEEL_BYTES),
    )


def read_wheel_refusal_within_budget(
    wheel_file: BinaryIO,
    wheel_name: str,
    declared_dist_info_directory: str,
    declared_dist_info_sha256: str,
    budget: ExpansionBudget,
) -> DistInfoRefusal | None:
    """Read why a whole wheel is refused, its expansion pass counted against a budget.

    Reads the wheel as :func:`read_wheel_refusal` describes, except that
    every member is decompressed against ``budget``. The ``.dist-info`` is
    still compared as :func:`read_dist_info_refusal` describes, under a
    budget of its own of :data:`~pragma_sdk.wheel.MAXIMUM_WHEEL_BYTES`, not
    against ``budget``.

    Args:
        wheel_file: The wheel file, opened in binary mode and seekable. It
            is left at its start on every return.
        wheel_name: The wheel's file name, for error messages.
        declared_dist_info_directory: Declared ``.dist-info`` directory name.
        declared_dist_info_sha256: Declared digest, as
            :func:`compute_dist_info_sha256` computes it.
        budget: Budget the expansion pass counts every member's decompressed
            bytes against; a wheel passing it is ``wheel_too_large``.

    Returns:
        Why the wheel is refused, or ``None`` when it stays within the
        budgets and its ``.dist-info`` matches the declaration.
    """
    try:
        with open_wheel_archive(wheel_file, wheel_name) as archive:
            require_wheel_within_budget(archive, wheel_name, budget)
            return read_dist_info_refusal(archive, wheel_name, declared_dist_info_directory, declared_dist_info_sha256)
    except WheelExpansionLimitError as error:
        return DistInfoRefusal(reason=DistInfoRefusalReason.WHEEL_TOO_LARGE, error=error)
    except (zipfile.BadZipFile, ValueError) as error:
        return DistInfoRefusal(reason=DistInfoRefusalReason.WHEEL_UNREADABLE, error=error)
    finally:
        wheel_file.seek(0)


def require_wheel_within_expansion_limit(archive: zipfile.ZipFile, wheel_name: str) -> None:
    """Refuse a wheel whose members together decompress past :data:`~pragma_sdk.wheel.MAXIMUM_WHEEL_BYTES`.

    Args:
        archive: The open wheel archive.
        wheel_name: The wheel's file name, for error messages.

    Raises:
        WheelExpansionLimitError: When the members decompress past the limit.
        zipfile.BadZipFile: When a member cannot be read.
    """  # noqa: DOC502
    require_wheel_within_budget(archive, wheel_name, ExpansionBudget(MAXIMUM_WHEEL_BYTES))


def require_wheel_within_budget(archive: zipfile.ZipFile, wheel_name: str, budget: ExpansionBudget) -> None:
    """Refuse a wheel whose members together decompress past a budget.

    Args:
        archive: The open wheel archive.
        wheel_name: The wheel's file name, for error messages.
        budget: Budget every member's decompressed bytes count against.

    Raises:
        WheelExpansionLimitError: When the members decompress past the budget.
        zipfile.BadZipFile: When a member cannot be read.
    """  # noqa: DOC502
    for member in archive.infolist():
        collections.deque(stream_archive_member_within_budget(archive, wheel_name, member, budget), maxlen=0)


def read_dist_info_refusal(
    archive: zipfile.ZipFile,
    wheel_name: str,
    declared_dist_info_directory: str,
    declared_dist_info_sha256: str,
) -> DistInfoRefusal | None:
    """Read why a wheel's ``.dist-info`` is refused against the directory and digest it was declared with.

    The ``.dist-info`` files are read under a budget of their own of
    :data:`~pragma_sdk.wheel.MAXIMUM_WHEEL_BYTES`. Files that cannot be read
    are reported as a refusal, not raised, so every refusal carries one
    :class:`DistInfoRefusalReason`: ``wheel_unreadable`` for a damaged
    archive or member, a member compressed with a method other than stored
    or deflate, two members sharing a name, or a wheel without a single
    ``.dist-info`` directory holding ``METADATA``; ``wheel_too_large`` for
    files that decompress past the budget; ``dist_info_directory_mismatch``
    and ``dist_info_sha256_mismatch`` for a wheel read whole that differs,
    the directory compared first.

    Args:
        archive: The open wheel archive.
        wheel_name: The wheel's file name, for error messages.
        declared_dist_info_directory: Declared ``.dist-info`` directory name.
        declared_dist_info_sha256: Declared digest, as
            :func:`compute_dist_info_sha256` computes it.

    Returns:
        Why the wheel is refused, or ``None`` when its ``.dist-info`` matches
        the declaration.
    """
    return read_dist_info_refusal_within_budget(
        archive,
        wheel_name,
        declared_dist_info_directory,
        declared_dist_info_sha256,
        ExpansionBudget(MAXIMUM_WHEEL_BYTES),
    )


def read_dist_info_refusal_within_budget(
    archive: zipfile.ZipFile,
    wheel_name: str,
    declared_dist_info_directory: str,
    declared_dist_info_sha256: str,
    budget: ExpansionBudget,
) -> DistInfoRefusal | None:
    """Read why a wheel's ``.dist-info`` is refused, its files counted against a budget.

    Reads and compares the ``.dist-info`` as :func:`read_dist_info_refusal`
    describes, except that its files are decompressed against ``budget``;
    files passing it are ``wheel_too_large``.

    Args:
        archive: The open wheel archive.
        wheel_name: The wheel's file name, for error messages.
        declared_dist_info_directory: Declared ``.dist-info`` directory name.
        declared_dist_info_sha256: Declared digest, as
            :func:`compute_dist_info_sha256` computes it.
        budget: Budget the ``.dist-info`` files' decompressed bytes count against.

    Returns:
        Why the wheel is refused, or ``None`` when its ``.dist-info`` matches
        the declaration.
    """
    try:
        dist_info_files = read_dist_info_files(archive, wheel_name, budget)
    except WheelExpansionLimitError as error:
        return DistInfoRefusal(reason=DistInfoRefusalReason.WHEEL_TOO_LARGE, error=error)
    except (zipfile.BadZipFile, ValueError) as error:
        return DistInfoRefusal(reason=DistInfoRefusalReason.WHEEL_UNREADABLE, error=error)

    if dist_info_files.directory != declared_dist_info_directory:
        return DistInfoRefusal(
            reason=DistInfoRefusalReason.DIRECTORY_MISMATCH,
            dist_info_directory=dist_info_files.directory,
        )

    wheel_dist_info_sha256 = compute_dist_info_sha256(dist_info_files.metadata, dist_info_files.entry_points)

    if wheel_dist_info_sha256 != declared_dist_info_sha256:
        return DistInfoRefusal(
            reason=DistInfoRefusalReason.SHA256_MISMATCH,
            dist_info_directory=dist_info_files.directory,
            dist_info_sha256=wheel_dist_info_sha256,
        )

    return None


def compute_dist_info_sha256(metadata: bytes, entry_points: bytes | None) -> str:
    """Compute the digest a wheel's ``METADATA`` and ``entry_points.txt`` are compared by.

    The SHA-256 runs over ``METADATA`` and then ``entry_points.txt``, each
    preceded by its length as 8 big-endian bytes. A wheel without
    ``entry_points.txt`` contributes nothing for it, so its digest differs
    from that of a wheel with an empty one. The ``.dist-info`` directory name
    is not part of the digest.

    Args:
        metadata: Contents of ``METADATA``.
        entry_points: Contents of ``entry_points.txt``, or ``None`` when the
            wheel has none.

    Returns:
        Lowercase hex SHA-256 digest.
    """
    digest = hashlib.sha256()

    for content in (metadata, entry_points):
        if content is None:
            continue

        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)

    return digest.hexdigest()
