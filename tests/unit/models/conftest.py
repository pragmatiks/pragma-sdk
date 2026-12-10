"""Fixtures of the model unit tests: a database resource type, its config and outputs classes, and one database."""

import pytest

from pragma_sdk.models.base import Config, Outputs, Resource
from pragma_sdk.models.references import Field


DatabaseConfig = type(
    "DatabaseConfig",
    (Config,),
    {
        "__doc__": "Database settings.\n\nAttributes:\n    size: Disk size in gigabytes.",
        "__annotations__": {"size": Field[int]},
    },
)

DatabaseOutputs = type(
    "DatabaseOutputs",
    (Outputs,),
    {
        "__doc__": "Database connection details.\n\nAttributes:\n    host: Host name.",
        "__annotations__": {"host": str},
    },
)

Database = type(
    "Database", (Resource[DatabaseConfig, DatabaseOutputs],), {"__doc__": "A database.", "resource": "database"}
)


@pytest.fixture
def database_config_class() -> type[Config]:
    """Provide the config class of the database resource type.

    Returns:
        A Config subclass declaring a ``size`` field.
    """
    return DatabaseConfig


@pytest.fixture
def database_outputs_class() -> type[Outputs]:
    """Provide the outputs class of the database resource type.

    Returns:
        An Outputs subclass declaring a ``host`` field.
    """
    return DatabaseOutputs


@pytest.fixture
def database_class() -> type[Resource]:
    """Provide the database resource type.

    Returns:
        A Resource subclass configured by the database config class, whose
        optional outputs are the database outputs class.
    """
    return Database


@pytest.fixture
def orders_database(database_class: type[Resource]) -> Resource:
    """Provide the ``orders`` database of the ``shop`` project.

    Args:
        database_class: The database resource type.

    Returns:
        The database, sized 10 gigabytes.
    """
    return database_class(project_id="shop", name="orders", config={"size": 10})
