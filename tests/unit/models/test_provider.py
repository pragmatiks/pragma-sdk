"""Unit tests of the canonical identity the provider catalog models render."""

from pragma_sdk.models.provider import Provider, ProviderInstallation


TIMESTAMP = "2026-12-10T12:00:00Z"


def test_provider_canonical_joins_prefix_with_name():
    """A catalog provider renders its identity as its prefix and name joined by a slash."""
    provider = Provider.model_validate({
        "prefix": "acme",
        "name": "postgres",
        "display_name": "PostgreSQL",
        "description": "Managed PostgreSQL databases.",
        "author": {"organization_id": "organization-1", "display_name": "Acme"},
        "tags": ["database"],
        "install_count": 3,
        "created_at": TIMESTAMP,
        "updated_at": TIMESTAMP,
    })

    assert provider.canonical == "acme/postgres"


def test_installation_canonical_joins_prefix_with_name():
    """An installation renders the identity of the provider it installs as its prefix and name joined by a slash."""
    installation = ProviderInstallation.model_validate({
        "prefix": "platform",
        "name": "gcp",
        "installed_at": TIMESTAMP,
        "created_at": TIMESTAMP,
        "updated_at": TIMESTAMP,
    })

    assert installation.canonical == "platform/gcp"
