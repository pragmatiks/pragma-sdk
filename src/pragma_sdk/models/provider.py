"""Provider models for the provider catalog."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import Base64Bytes, BaseModel, ConfigDict, Field, computed_field

from pragma_sdk.models.api import Blocker
from pragma_sdk.models.enums import (
    AdmissionFailureCategory,
    InstallationLifecycleState,
    InstallationOperationType,
    ProviderScope,
    VersionStatus,
)
from pragma_sdk.models.upload import UploadAddress


class ProviderAuthor(BaseModel):
    """Author information for a provider.

    Every provider is owned by exactly one publishing organization,
    identified by ``organization_id``. First-party providers are owned
    by the reserved ``pragmatiks`` organization. ``display_name`` is the
    human-facing label shown in catalog listings and the web UI.
    """

    organization_id: str
    display_name: str


class Provider(BaseModel):
    """Full provider metadata.

    Provider identity is stored as two separate fields: ``prefix`` and
    ``name``. The ``prefix`` is an opaque namespace token (either the
    literal ``"platform"`` for catalog providers owned by Pragmatiks or
    a customer organization slug). The ``name`` is the provider's short
    name (e.g. ``pragma``, ``gcp``). Use the :attr:`canonical` property
    when a display string or URL path is needed.
    """

    prefix: str = Field(frozen=True)
    name: str = Field(frozen=True)
    display_name: str
    description: str
    author: ProviderAuthor
    scope: ProviderScope = ProviderScope.PUBLIC
    icon_url: str | None = None
    readme: str | None = None
    tags: list[str]
    latest_version: str | None = None
    install_count: int
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def canonical(self) -> str:
        """Slash-joined ``prefix/name`` canonical string.

        Returns:
            Display form of the provider identity, used in CLI output,
            web UI labels, and URL paths.
        """
        return f"{self.prefix}/{self.name}"


class ProviderVersion(BaseModel):
    """A version of a provider, from its declaration through admission.

    Declaring the version returns it ``awaiting_wheel``, as a
    :class:`DeclaredProviderVersion` carrying the address its wheel is
    uploaded to. Once the wheel is in storage the platform records it
    ``staged`` and ``queued``; the organization's provider host then admits
    it (``admitting``) and the platform publishes it (``promoting``).
    Admission ends it ``published``, which fills the fields read from the
    admitted wheel, or ``failed``, which sets ``failure_category`` and
    ``error_message``.

    Attributes:
        distribution_name: Distribution name the wheel is published under,
            derived from the organization slug and the provider's short name.
        operation_id: Publish operation that declared the version; a new
            declaration of the same version replaces it. Set only when the
            caller's organization authored the version, ``None`` for every
            other reader.
        wheel_filename: Filename the wheel is stored under, carrying
            ``distribution_name``.
        wheel_sha256: Declared SHA-256 digest of the wheel, renamed to
            ``distribution_name`` before it was declared.
        package: Importable Python package the provider's entry point names.
        summary: Summary from the wheel's metadata; it becomes the catalog
            description when this version creates the provider.
        keywords: Keywords from the wheel's metadata; they become the catalog
            tags when this version creates the provider.
        python_version: Exact Python version admission resolved the provider
            on, such as ``"3.14.2"``; installs use this same patch release.
            ``None`` until admitted.
        sdk_version: Pragmatiks SDK version the provider was admitted with.
            ``None`` until admitted.
        protocol_versions: Host protocol versions the provider speaks.
            Empty until admitted; ``status`` says whether it was.
        embedded_providers: Pragmatiks providers installed with this one,
            mapping distribution name to version. Empty until admitted.
        schemas: Resource type schemas the provider declares. ``None`` until
            admitted.
        operation_deadline_at: When admission must finish. ``None`` until the
            organization's provider host takes the version.
        status: Where the version is between publish and admission.
        failure_category: Why admission failed. Set only when ``status``
            is ``failed``.
        error_message: Human-readable reason the version failed, ready to show.
    """

    prefix: str = Field(frozen=True)
    name: str = Field(frozen=True)
    version: str = Field(frozen=True)
    distribution_name: str = Field(frozen=True)
    operation_id: str | None = None
    wheel_filename: str | None = None
    wheel_sha256: str | None = None
    package: str | None = None
    summary: str | None = None
    keywords: list[str] = Field(default_factory=list)
    python_version: str | None = None
    sdk_version: str | None = None
    protocol_versions: list[int] = Field(default_factory=list)
    embedded_providers: dict[str, str] = Field(default_factory=dict)
    schemas: list[dict[str, Any]] | None = None
    operation_deadline_at: datetime | None = None
    changelog: str | None = None
    status: VersionStatus
    published_at: datetime | None = None
    failure_category: AdmissionFailureCategory | None = None
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def canonical(self) -> str:
        """Slash-joined ``prefix/name`` canonical string.

        Returns:
            Display form of the provider identity this version belongs to.
        """
        return f"{self.prefix}/{self.name}"


class DeclaredProviderVersion(ProviderVersion):
    """A provider version as its publish declaration returns it.

    Its input carries the signed upload address, which a failed validation
    shows, and its serialization carries, as :class:`UploadAddress`
    describes; a malformed address fails its validation.

    Attributes:
        operation_id: Publish operation the declaration issued; the wheel is
            staged under it.
        wheel_upload: Address the wheel is uploaded to, set only while the
            version is ``awaiting_wheel``; ``None`` once the wheel was
            received. The field names the address's role on a version; its
            type is the address every upload to storage uses.
    """

    model_config = ConfigDict(hide_input_in_errors=True)

    operation_id: str = Field(min_length=1)
    wheel_upload: UploadAddress | None = None


class ProviderVersionDeclaration(BaseModel):
    """What a provider wheel claims about itself, declared before it is uploaded.

    ``POST /providers/publish`` checks the declaration and records the version
    ``awaiting_wheel``; the wheel uploaded afterwards must match it. The
    wheel is declared already renamed to its distribution name, as
    :func:`~pragma_sdk.wheel_rename.rename_provider_wheel` renames it.
    ``metadata`` and ``entry_points`` are given as base64 text, hold the
    decoded bytes, and serialize back to base64 text.

    Attributes:
        wheel_filename: Filename of the renamed wheel, such as
            ``fubar_postgresql-1.0.0-py3-none-any.whl``.
        wheel_sha256: Hex SHA-256 digest of the renamed wheel file.
        wheel_size: Size of the renamed wheel file in bytes.
        dist_info_directory: Name of the renamed wheel's ``.dist-info``
            directory, such as ``fubar_postgresql-1.0.0.dist-info``.
        metadata: Contents of the wheel's ``METADATA`` file.
        entry_points: Contents of the wheel's ``entry_points.txt``, or
            ``None`` when the wheel has none.
        changelog: Release notes for this version, or ``None``.
    """

    wheel_filename: str
    wheel_sha256: str
    wheel_size: int
    dist_info_directory: str
    metadata: Base64Bytes
    entry_points: Base64Bytes | None = None
    changelog: str | None = None


class ProviderInstallation(BaseModel):
    """A provider installed in the current tenant.

    Attributes:
        prefix: Namespace token of the installed provider.
        name: Provider short name within the prefix.
        installed_version: Version the installation last served, or ``None``
            when no operation has reached ``ready`` yet.
        config: Environment variables passed only to this provider.
        installed_at: When the provider was first installed.
        created_at: Creation timestamp.
        updated_at: Last update timestamp.
        lifecycle_state: Where the installation is: ``pending``,
            ``processing``, ``ready``, ``failed`` or ``deleting``.
        operation_type: The installation's latest operation: ``install``,
            ``upgrade``, ``downgrade``, ``start`` or ``uninstall``.
        operation_version: Version the latest operation targets; installing
            again without a version installs it.
        failure_message: User-facing reason of the last failed operation:
            set while the installation is ``failed``, while it is ``ready``
            after an upgrade or downgrade failed with the previous version
            still serving (that text reads "Upgrading <provider> to
            <version> failed: <what went wrong> The installed version keeps
            serving; <recovery>"), and while it is ``deleting`` and the
            provider could not start to tear down its resources (uninstalling
            again starts it once more); ``None`` otherwise.
        operation_running: Whether the latest operation still runs: true
            while the installation is ``pending`` or ``processing``, or
            ``ready`` under a host boot's ``start``; false once it settled.
        blockers: Resources the uninstall waits for, with why and the
            command that clears each; empty unless the installation is
            ``deleting``.
    """

    prefix: str = Field(frozen=True)
    name: str = Field(frozen=True)
    installed_version: str | None = None
    config: dict[str, str] | None = None
    installed_at: datetime
    created_at: datetime
    updated_at: datetime
    lifecycle_state: InstallationLifecycleState | None = None
    operation_type: InstallationOperationType | None = None
    operation_version: str | None = None
    failure_message: str | None = None
    operation_running: bool = False
    blockers: list[Blocker] = Field(default_factory=list)

    @computed_field
    @property
    def canonical(self) -> str:
        """Slash-joined ``prefix/name`` canonical string.

        Returns:
            Display form of the provider identity this installation
            targets.
        """
        return f"{self.prefix}/{self.name}"


class ProviderInstallationEvent(BaseModel):
    """One entry of an installation's history, kept for 30 days.

    The history outlives an uninstall, so it still answers after the
    installation row is gone.

    Attributes:
        from_state: State the installation left.
        to_state: State the installation entered, or ``uninstalled`` when the
            uninstall removed it.
        operation_id: Operation that caused the transition.
        operation_type: Kind of that operation: ``install``, ``upgrade``,
            ``downgrade``, ``start`` or ``uninstall``.
        version: Version the installation runs once the event's change is
            done; for a failed upgrade or downgrade that keeps the installed
            version serving, that installed version (its message names the
            target that failed).
        message: What happened, such as ``started``, ``stopped: host
            restarted`` or the failure text; ``None`` for a transition that
            needs none.
        cause: Detail behind a failure, such as the build step's output,
            or how Pragmatiks stopped a worker it replaced (``stopped: did
            not answer a cancel``), also on a successful change; ``None``
            otherwise.
        occurred_at: When the transition happened.
    """

    from_state: InstallationLifecycleState | None = None
    to_state: InstallationLifecycleState | Literal["uninstalled"]
    operation_id: str | None = None
    operation_type: InstallationOperationType | None = None
    version: str | None = None
    message: str | None = None
    cause: str | None = None
    occurred_at: datetime


class PaginatedResponse[T](BaseModel):
    """Paginated API response wrapper."""

    items: list[T]
    total: int
    limit: int
    offset: int
