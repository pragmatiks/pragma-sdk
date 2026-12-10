"""Fixtures of the integration tests: wheel files on disk, and provider distributions with their module sources."""

import importlib
import sys
import zipfile
from collections.abc import Callable, Iterator, Mapping, Sequence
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


RESOURCE_MODULE = '''"""Resource types of a test provider."""

from pragma_sdk import Config, Field, Outputs, Provider, Resource


provider = Provider()


class PartConfig(Config):
    """Configuration of a part.

    Attributes:
        size: Size of the part.
    """

    size: Field[int]


class PartOutputs(Outputs):
    """Outputs of a part.

    Attributes:
        size: Size of the part.
    """

    size: int


@provider.resource("{resource}")
class {class_name}(Resource[PartConfig, PartOutputs]):
    """A part.

    It fits.
    """
{body}'''
"""Source of a module registering one resource type, formatted with ``resource``, ``class_name`` and ``body``."""

OBSERVED_BODY = "\n    async def on_observe(self) -> PartOutputs | None:\n        return None\n"
"""Class body defining ``on_observe``."""


@pytest.fixture
def build_resource_module() -> Callable[..., str]:
    """Provide a builder of the source of a module registering one resource type.

    Returns:
        A function building the source, as
        ``build(resource, class_name, body=OBSERVED_BODY)``.
    """

    def build(resource: str, class_name: str, body: str = OBSERVED_BODY) -> str:
        """Build the source of a module registering one resource type, configured and put out by its size.

        Args:
            resource: Resource type name the class registers.
            class_name: Name of the resource class.
            body: Class body after its docstring; by default one defining ``on_observe``.

        Returns:
            The module source.
        """
        return RESOURCE_MODULE.format(resource=resource, class_name=class_name, body=body)

    return build


type InstallDistribution = Callable[[str, str | None, Mapping[str, str]], None]
"""Installs a distribution from its name, its ``entry_points.txt`` text and the source of its modules."""


@pytest.fixture
def install_distribution(tmp_path: Path) -> Iterator[InstallDistribution]:
    """Provide an installer of distributions into a directory appended to ``sys.path`` for the test.

    On teardown ``sys.path`` is restored, the path importer cache forgets
    every entry under the directory, every module under a top-level name an
    installed distribution wrote leaves ``sys.modules`` and the import
    caches are invalidated, so no later test sees an installed distribution
    or its modules.

    Args:
        tmp_path: Directory of the test.

    Yields:
        A function installing a distribution, as
        ``install(name, entry_points, modules)``.
    """
    site_directory = tmp_path / "site-packages"
    site_directory.mkdir()
    import_path = list(sys.path)
    top_level_names: set[str] = set()

    def install(name: str, entry_points: str | None, modules: Mapping[str, str]) -> None:
        """Write a distribution's modules and its ``.dist-info`` metadata, then invalidate the import caches.

        Args:
            name: Lowercase distribution name, written to ``METADATA``; its version is ``1.0.0``.
            entry_points: ``entry_points.txt`` text, or ``None`` to write no such file.
            modules: Source of each module, keyed by its path relative to the
                import path, such as ``acme_widgets/__init__.py``.
        """
        dist_info_directory = site_directory / f"{name.replace('-', '_')}-1.0.0.dist-info"
        dist_info_directory.mkdir()
        (dist_info_directory / "METADATA").write_text(
            f"Metadata-Version: 2.4\nName: {name}\nVersion: 1.0.0\n", encoding="utf-8"
        )

        if entry_points is not None:
            (dist_info_directory / "entry_points.txt").write_text(entry_points, encoding="utf-8")

        for module_path, source in modules.items():
            module_file = site_directory / module_path
            module_file.parent.mkdir(parents=True, exist_ok=True)
            module_file.write_text(source, encoding="utf-8")
            top_level_names.add(Path(module_path).parts[0].removesuffix(".py"))

        importlib.invalidate_caches()

    sys.path.append(str(site_directory))

    yield install

    sys.path[:] = import_path

    site_entries = [path_entry for path_entry in sys.path_importer_cache if path_entry.startswith(str(site_directory))]
    for path_entry in site_entries:
        del sys.path_importer_cache[path_entry]

    for module_name in [module_name for module_name in sys.modules if module_name.partition(".")[0] in top_level_names]:
        del sys.modules[module_name]

    importlib.invalidate_caches()
