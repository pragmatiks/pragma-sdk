"""Unit tests of the declared-version note and the version without its upload address."""

from datetime import UTC, datetime

import pytest

from pragma_sdk.models import DeclaredProviderVersion, ProviderVersion, UploadAddress, VersionStatus
from pragma_sdk.wheel_publish import build_version_without_upload_address, noting_declared_version


VERSION_FIELDS = {
    "prefix": "acme",
    "name": "postgres",
    "version": "1.2.0",
    "distribution_name": "acme-postgres",
    "operation_id": "operation-1",
    "status": VersionStatus.AWAITING_WHEEL,
    "created_at": datetime(2026, 12, 10, tzinfo=UTC),
    "updated_at": datetime(2026, 12, 10, tzinfo=UTC),
}

DECLARED_VERSION = DeclaredProviderVersion.model_validate({
    **VERSION_FIELDS,
    "wheel_upload": UploadAddress(
        url="https://storage.test/wheels/acme_postgres-1.2.0-py3-none-any.whl?signature=abc",
        headers={},
        expires_at=datetime(2026, 12, 11, tzinfo=UTC),
    ),
})


def test_error_inside_block_names_declared_version():
    """An error raised inside the block gains a note naming the provider, version and publish operation."""
    with pytest.raises(ValueError, match="latest") as error_info, noting_declared_version(DECLARED_VERSION):
        int("latest")

    assert error_info.value.__notes__ == ["Declared as acme/postgres 1.2.0 in publish operation operation-1."]


def test_version_drops_upload_address():
    """The declared version is returned as a plain version, without its upload address."""
    assert build_version_without_upload_address(DECLARED_VERSION) == ProviderVersion.model_validate(VERSION_FIELDS)
