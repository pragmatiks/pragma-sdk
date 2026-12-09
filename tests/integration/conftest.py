"""Fixtures of the integration tests: wheel files written to disk."""

import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest


@pytest.fixture
def wheel_writer() -> Callable[[Path, Sequence[tuple[str, bytes]]], Path]:
    """Provide a writer of deflated zip archives to disk.

    Returns:
        A function writing an archive from its members, as
        ``write(wheel_path, members)``.
    """

    def write(wheel_path: Path, members: Sequence[tuple[str, bytes]]) -> Path:
        """Write a deflated zip archive to a file.

        Args:
            wheel_path: Path of the file to write.
            members: The members in archive order, each a name with its content.

        Returns:
            ``wheel_path``.
        """
        with zipfile.ZipFile(wheel_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, content in members:
                archive.writestr(name, content)

        return wheel_path

    return write
