"""Unit tests of the top-level keys a model class accepts."""

from pydantic import AliasChoices, AliasPath, BaseModel, Field, create_model

from pragma_sdk.models.declared_keys import compute_declared_keys


PlacementConfig = create_model(
    "PlacementConfig",
    __base__=BaseModel,
    size=(int, ...),
    zone=(str, Field(alias="availability_zone")),
    region=(str, Field(validation_alias=AliasChoices("region_name", AliasPath("location", "region")))),
)


def test_declared_keys_include_every_alias():
    """The declared keys are each field's name, alias, alias choices and the first key of each alias path."""
    assert compute_declared_keys(PlacementConfig) == {
        "size",
        "zone",
        "availability_zone",
        "region",
        "region_name",
        "location",
    }
