"""Fixtures of the unit tests: wheel archives built in memory, and the parts of a gear resource type."""

import io
import warnings
import zipfile
from collections.abc import Callable, Coroutine, Sequence
from typing import Any

import pytest

from pragma_sdk.models import Config, ImmutableField, Outputs, Resource
from pragma_sdk.wheel_central_directory import (
    END_RECORD,
    END_RECORD_SIGNATURE,
    ZIP64_END_RECORD,
    ZIP64_END_RECORD_SIGNATURE,
    ZIP64_LOCATOR,
    ZIP64_LOCATOR_SIGNATURE,
)


GearConfig = type(
    "GearConfig",
    (Config,),
    {
        "__doc__": "Configuration of a gear.\n\nAttributes:\n    teeth: Number of teeth.",
        "__annotations__": {"teeth": ImmutableField[int]},
    },
)

GearOutputs = type(
    "GearOutputs",
    (Outputs,),
    {
        "__doc__": "Outputs of a gear.\n\nAttributes:\n    ratio: Gear ratio.",
        "__annotations__": {"ratio": float},
    },
)


@pytest.fixture
def build_wheel() -> Callable[..., io.BytesIO]:
    """Provide a builder of zip archives held in memory.

    Returns:
        A function building an archive from its members, as
        ``build(members, compression=zipfile.ZIP_STORED)``.
    """

    def build(
        members: Sequence[tuple[zipfile.ZipInfo | str, bytes]],
        compression: int = zipfile.ZIP_STORED,
    ) -> io.BytesIO:
        """Build a zip archive in memory.

        Args:
            members: The members in archive order, each a name or a
                :class:`zipfile.ZipInfo` with its content; two may share a name.
            compression: Compression method of the members given by name; a
                :class:`zipfile.ZipInfo` carries its own.

        Returns:
            The archive's bytes, positioned at their start.
        """
        archive_file = io.BytesIO()

        with warnings.catch_warnings(action="ignore"), zipfile.ZipFile(archive_file, "w", compression) as archive:
            for member, content in members:
                archive.writestr(member, content)

        archive_file.seek(0)
        return archive_file

    return build


@pytest.fixture
def build_end_record() -> Callable[[int], bytes]:
    """Provide a builder of zip end of central directory records without a comment.

    Returns:
        A function building the record from the central directory size it
        states, as ``build(central_directory_size)``.
    """

    def build(central_directory_size: int) -> bytes:
        """Build a zip end of central directory record without a comment.

        Args:
            central_directory_size: Central directory size the record states.

        Returns:
            The record's bytes.
        """
        return END_RECORD.pack(END_RECORD_SIGNATURE, 0, 0, 0, 0, central_directory_size, 0, 0)

    return build


@pytest.fixture
def build_zip64_archive(build_end_record: Callable[[int], bytes]) -> Callable[..., io.BytesIO]:
    """Provide a builder of archives holding nothing but a zip64 end record, its locator and the end record.

    Args:
        build_end_record: Builder of the end record closing the archive.

    Returns:
        A function building the archive, as ``build(locator_disk_count=1,
        locator_record_offset=0, record_signature=ZIP64_END_RECORD_SIGNATURE,
        central_directory_size=10)``.
    """

    def build(
        locator_disk_count: int = 1,
        locator_record_offset: int = 0,
        record_signature: bytes = ZIP64_END_RECORD_SIGNATURE,
        central_directory_size: int = 10,
    ) -> io.BytesIO:
        """Build an archive holding a zip64 end record at its start, then the zip64 locator and the end record.

        Args:
            locator_disk_count: Number of disks the locator states.
            locator_record_offset: Offset of the zip64 end record the locator states.
            record_signature: Signature the zip64 end record opens with.
            central_directory_size: Central directory size the zip64 end
                record states, with the central directory at offset 0.

        Returns:
            The archive, whose end record states a central directory of
            ``0xFFFFFFFF`` bytes.
        """
        zip64_end_record = ZIP64_END_RECORD.pack(
            record_signature, ZIP64_END_RECORD.size - 12, 45, 45, 0, 0, 0, 0, central_directory_size, 0
        )
        locator = ZIP64_LOCATOR.pack(ZIP64_LOCATOR_SIGNATURE, 0, locator_record_offset, locator_disk_count)
        return io.BytesIO(zip64_end_record + locator + build_end_record(0xFFFFFFFF))

    return build


@pytest.fixture
def gear_resource_base() -> type[Resource]:
    """Provide the Resource base of gears, configured by their teeth and putting out their ratio.

    Returns:
        ``Resource`` parametrized with the gear's Config and Outputs classes.
    """
    return Resource[GearConfig, GearOutputs]


@pytest.fixture
def observe_gear() -> Callable[[Resource], Coroutine[Any, Any, None]]:
    """Provide an ``on_observe`` reporting no external gear.

    Returns:
        The coroutine function.
    """

    async def observe(gear: Resource) -> None:
        """Report no external gear.

        Args:
            gear: The gear.
        """

    return observe
