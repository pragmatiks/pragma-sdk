"""Integration tests of the catalog schemas loaded from a provider package installed under ``tmp_path``."""

from collections.abc import Callable, Mapping

from pragma_sdk.provider.loading import load_provider_schemas


type InstallDistribution = Callable[[str, str | None, Mapping[str, str]], None]


def test_provider_schemas_are_catalog_entries_of_its_resource_types(
    install_distribution: InstallDistribution, build_resource_module: Callable[..., str]
):
    """A provider package's resource types load as catalog entries under the given catalog name."""
    install_distribution(
        "acme-widgets",
        None,
        {"acme_widgets/__init__.py": "", "acme_widgets/parts.py": build_resource_module("part", "Part")},
    )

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
            "part",
            "A part.",
            {"size": {"$ref": "#/$defs/Field_int_"}},
            {"size": "Size of the part."},
            {"size": {"title": "Size", "type": "integer"}},
            {"size": "Size of the part."},
        )
    ]
