"""Integration tests of the bounded wheel read against wheel files on disk."""

import hashlib
import zipfile
from pathlib import Path

from pragma_sdk.wheel import read_wheel_declaration


METADATA = b"Metadata-Version: 2.4\nName: fubar-postgresql\nVersion: 1.0.0\n"
"""``METADATA`` of the wheel written to disk."""

ENTRY_POINTS = b"[pragma.provider]\npostgresql = fubar_postgresql\n"
"""``entry_points.txt`` of the wheel written to disk."""


def test_wheel_on_disk_is_declared_by_its_dist_info_files(tmp_path: Path):
    """A wheel file on disk is declared by its filename, digest, size, .dist-info directory and files."""
    wheel_path = tmp_path / "fubar_postgresql-1.0.0-py3-none-any.whl"

    with zipfile.ZipFile(wheel_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("fubar_postgresql/__init__.py", b"")
        archive.writestr("fubar_postgresql-1.0.0.dist-info/METADATA", METADATA)
        archive.writestr("fubar_postgresql-1.0.0.dist-info/entry_points.txt", ENTRY_POINTS)

    declaration = read_wheel_declaration(wheel_path, changelog="First release.")

    assert declaration.wheel_filename == wheel_path.name
    assert declaration.wheel_sha256 == hashlib.sha256(wheel_path.read_bytes()).hexdigest()
    assert declaration.wheel_size == wheel_path.stat().st_size
    assert declaration.dist_info_directory == "fubar_postgresql-1.0.0.dist-info"
    assert declaration.metadata == METADATA
    assert declaration.entry_points == ENTRY_POINTS
    assert declaration.changelog == "First release."
