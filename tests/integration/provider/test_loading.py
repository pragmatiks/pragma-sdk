"""Integration tests of the catalog schemas loaded from a provider package installed under ``tmp_path``."""

from collections.abc import Callable, Mapping

from pragma_sdk.provider.loading import load_provider_schemas


type InstallDistribution = Callable[[str, str | None, Mapping[str, str]], None]

GEARS_MODULE = '''"""Resource types of a test provider."""

from pragma_sdk import Config, Field, Outputs, Provider, Resource


provider = Provider()


class GearConfig(Config):
    """Configuration of a gear.

    Attributes:
        teeth: Number of teeth.
    """

    teeth: Field[int]


class GearOutputs(Outputs):
    """Outputs of a gear.

    Attributes:
        ratio: Gear ratio.
    """

    ratio: float


@provider.resource("gear")
class Gear(Resource[GearConfig, GearOutputs]):
    """A gear.

    It turns.
    """

    async def on_observe(self) -> GearOutputs | None:
        return None
'''
"""Source of a module registering the ``gear`` resource type."""


def test_provider_schemas_are_catalog_entries_of_its_resource_types(install_distribution: InstallDistribution):
    """A provider package's resource types load as catalog entries under the given catalog name."""
    install_distribution("acme-widgets", None, {"acme_widgets/__init__.py": "", "acme_widgets/gears.py": GEARS_MODULE})

    entries = load_provider_schemas("acme_widgets", "acme/widgets")

    assert [
        (
            entry["provider"],
            entry["resource"],
            entry["description"],
            entry["config_schema"]["properties"],
            entry["field_descriptions"],
            entry["outputs_schema"]["properties"],
            entry["output_descriptions"],
        )
        for entry in entries
    ] == [
        (
            "acme/widgets",
            "gear",
            "A gear.",
            {"teeth": {"$ref": "#/$defs/Field_int_"}},
            {"teeth": "Number of teeth."},
            {"ratio": {"title": "Ratio", "type": "number"}},
            {"ratio": "Gear ratio."},
        )
    ]
