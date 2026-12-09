#!/usr/bin/env python3
"""Fail when a file under ``tests`` breaks the test layout.

``tests`` holds only the ``unit`` and ``integration`` directories. Under
them, every file is a ``conftest.py`` or a ``test_<name>.py`` whose path
mirrors a source module: ``tests/<layer>/<sub>/test_<name>.py`` tests
``src/<import package>/<sub>/<name>.py``, where the import package is the
one directory in ``src``. A test file defines no class. ``__pycache__``
directories are skipped wherever they sit, and a repository without
``tests`` passes.

Run from the repository root as ``python3 scripts/check_test_files.py``;
prints one line per finding and exits 1 when there is any.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path


SOURCE_DIRECTORY = Path("src")
"""Directory holding the repository's one import package."""

TESTS_DIRECTORY = Path("tests")
"""Directory holding every test layer."""

LAYERS = frozenset({"unit", "integration"})
"""Directories allowed directly under ``tests``."""

CONFTEST_NAME = "conftest.py"
"""Name of a pytest fixture module."""

TEST_FILE_PREFIX = "test_"
"""Prefix of every test module's name."""

BYTECODE_CACHE_NAME = "__pycache__"
"""Name of the directory Python writes compiled modules to, skipped everywhere."""


def compute_source_path(import_package: Path, test_file: Path, layer_directory: Path) -> Path:
    """Compute the source module a test module mirrors.

    Args:
        import_package: The one directory under ``src``.
        test_file: A ``test_<name>.py`` under the layer.
        layer_directory: ``tests/<layer>``.

    Returns:
        ``src/<import package>/<sub>/<name>.py``.
    """
    relative = test_file.relative_to(layer_directory)

    return import_package / relative.parent / relative.name.removeprefix(TEST_FILE_PREFIX)


def check_test_module(test_file: Path) -> list[str]:
    """Check that a test module defines no class.

    Args:
        test_file: A test module.

    Returns:
        One finding per class it defines.
    """
    tree = ast.parse(test_file.read_text(), filename=str(test_file))

    return [
        f"{test_file}:{node.lineno}: defines class {node.name}; write tests as module-level functions"
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef)
    ]


def check_layer_file(import_package: Path, layer_directory: Path, path: Path) -> list[str]:
    """Check one file under a test layer.

    Args:
        import_package: The one directory under ``src``.
        layer_directory: ``tests/<layer>``.
        path: A file under the layer.

    Returns:
        The findings for the file.
    """
    if path.name == CONFTEST_NAME:
        return check_test_module(path)

    if not (path.name.startswith(TEST_FILE_PREFIX) and path.suffix == ".py"):
        return [f"{path}: only conftest.py and test_<module>.py files belong under {layer_directory}"]

    source_path = compute_source_path(import_package, path, layer_directory)
    findings = check_test_module(path)

    if not source_path.is_file():
        findings.insert(0, f"{path}: tests {source_path}, which does not exist")

    return findings


def list_layer_files(layer_directory: Path) -> list[Path]:
    """List the files under a test layer, outside every ``__pycache__``.

    Args:
        layer_directory: ``tests/<layer>``.

    Returns:
        The files, sorted.
    """
    return [
        path
        for path in sorted(layer_directory.rglob("*"))
        if path.is_file() and BYTECODE_CACHE_NAME not in path.relative_to(layer_directory).parts
    ]


def list_import_packages() -> list[Path]:
    """List the directories under ``src``, outside ``__pycache__``.

    Returns:
        The directories; empty when there is no ``src``.
    """
    if not SOURCE_DIRECTORY.is_dir():
        return []

    return [path for path in SOURCE_DIRECTORY.iterdir() if path.is_dir() and path.name != BYTECODE_CACHE_NAME]


def check_tests(import_package: Path) -> list[str]:
    """Check every file under ``tests``.

    Args:
        import_package: The one directory under ``src``.

    Returns:
        The findings for the tests.
    """
    findings: list[str] = []

    for child in sorted(TESTS_DIRECTORY.iterdir()):
        if child.name == BYTECODE_CACHE_NAME:
            continue

        if child.name not in LAYERS or not child.is_dir():
            findings.append(f"{child}: only the unit and integration directories belong under {TESTS_DIRECTORY}")
            continue

        for path in list_layer_files(child):
            findings.extend(check_layer_file(import_package, child, path))

    return findings


def main() -> int:
    """Check the repository's tests.

    Returns:
        0 when the layout holds or there is no ``tests``, else 1.
    """
    if not TESTS_DIRECTORY.is_dir():
        return 0

    import_packages = list_import_packages()

    if len(import_packages) == 1:
        findings = check_tests(import_packages[0])
    else:
        findings = [f"{TESTS_DIRECTORY}: {SOURCE_DIRECTORY} must hold exactly one import package"]

    for finding in findings:
        print(finding, file=sys.stderr)

    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
