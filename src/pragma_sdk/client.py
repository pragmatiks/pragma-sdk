"""HTTP clients for the Pragma API."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import AsyncGenerator, Generator
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import quote

import httpx

from pragma_sdk.auth import BearerAuth
from pragma_sdk.blocking import run_in_worker_thread
from pragma_sdk.client_log_follow import LogFollowEvent, parse_log_follow_stream, parse_log_follow_stream_async
from pragma_sdk.config import get_token_for_context
from pragma_sdk.exceptions import (
    LogFollowInterruptedError,
    ProjectMismatchError,
    ResourceDeletedError,
    ResourceFailedError,
)
from pragma_sdk.file_upload import (
    declare_file_upload_when_free,
    declare_file_upload_when_free_async,
    open_upload_source,
    open_upload_source_async,
    read_content_md5,
    reporting_changed_source,
    send_file_upload,
    send_file_upload_async,
    wait_file_stored,
    wait_file_stored_async,
)
from pragma_sdk.models import (
    ApiKey,
    CreatedApiKey,
    DeclaredFileUpload,
    DeclaredProviderVersion,
    FileMetadata,
    FileUploadDeclaration,
    FileUploadProgress,
    LifecycleEventFrame,
    MemberRole,
    Organization,
    OrganizationMember,
    OrganizationStatusResponse,
    PaginatedResponse,
    Provider,
    ProviderInstallation,
    ProviderInstallationEvent,
    ProviderScope,
    ProviderVersion,
    ProviderVersionDeclaration,
    Resource,
    ResourceHistoryEvent,
    ResourceSchema,
    TeardownResponse,
    UploadAddress,
    UploadOutcome,
    UserInfo,
)
from pragma_sdk.models.identity import validate_segment
from pragma_sdk.models.project import (
    CreateProjectRequest,
    DeleteProjectRequest,
    Project,
    ProjectDeletionResponse,
    ProjectDetail,
    UpdateProjectRequest,
)
from pragma_sdk.types import HealthStatus, LifecycleState, LogEntry, Vitals
from pragma_sdk.wheel import read_wheel_declaration
from pragma_sdk.wheel_publish import (
    build_version_without_upload_address,
    noting_declared_version,
    temporary_renamed_wheel_directory,
    temporary_renamed_wheel_directory_async,
)
from pragma_sdk.wheel_rename import rename_provider_wheel
from pragma_sdk.wheel_upload import upload_wheel, upload_wheel_async


LIFECYCLE_STREAM_READ_TIMEOUT_SECONDS = 30.0
"""Seconds the lifecycle event stream may stay silent: two of the API's keepalive intervals."""

LOG_FOLLOW_READ_TIMEOUT_SECONDS = 60.0
"""Seconds a followed log stream may stay silent; the API writes a keep-alive well within it."""


def validate_provider_name(provider_name: str) -> str:
    """Validate and return a namespaced provider name for URL construction.

    Args:
        provider_name: Provider name in 'org/name' format.

    Returns:
        The validated provider name, already suitable for URL paths.

    Raises:
        ValueError: If name is not in 'org/name' format.
    """
    if "/" not in provider_name:
        raise ValueError(f"Provider name must be namespaced as 'org/name', got: {provider_name!r}")

    org, name = provider_name.split("/", 1)

    if not org or not name or "/" in name:
        raise ValueError(f"Provider name must be namespaced as 'org/name', got: {provider_name!r}")

    return provider_name


class BaseClient:
    """Base class for Pragma API clients with shared initialization logic."""

    base_url: str
    timeout: float

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 30.0,
        auth_token: str | None | object = ...,
        context: str | None = None,
        require_auth: bool = False,
    ):
        """Initialize client with automatic token discovery.

        Args:
            base_url: API URL. Defaults to PRAGMA_API_URL env var or https://api.pragmatiks.io.
            timeout: Request timeout in seconds.
            auth_token: Bearer token. Omit for auto-discovery, pass None to disable auth.
            context: Named context for token lookup (e.g., 'production').
            require_auth: Raise if no token can be discovered.

        Raises:
            ValueError: If require_auth is True and no token is found.
        """
        self.base_url = base_url or os.getenv("PRAGMA_API_URL", "https://api.pragmatiks.io")
        self.timeout = timeout

        if auth_token is ...:
            resolved_token = get_token_for_context(context)

            if require_auth and resolved_token is None:
                context_display = context or "default"
                raise ValueError(
                    f"Authentication required but no token found for context '{context_display}'. "
                    f"Set PRAGMA_AUTH_TOKEN environment variable, "
                    f"set PRAGMA_AUTH_TOKEN_{context_display.upper()} for context-specific auth, "
                    f"or run 'pragma login'."
                )
        else:
            resolved_token = auth_token if isinstance(auth_token, str) else None

        self.auth = BearerAuth(resolved_token) if resolved_token else None

    @property
    def auth_token(self) -> str | None:
        """Bearer token the client authenticates with.

        Returns:
            The token, or None when the client holds no credentials.
        """
        return self.auth.token if self.auth else None


class PragmaClient(BaseClient):
    """Synchronous client for the Pragma API.

    Example:
        >>> with PragmaClient() as client:
        ...     resources = client.list_resources(provider="example")
        ...     resource = client.get_resource("example", "database", "my-db")
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 30.0,
        auth_token: str | None | object = ...,
        context: str | None = None,
        require_auth: bool = False,
        upload_transport: httpx.BaseTransport | None = None,
    ):
        """Initialize the synchronous Pragma client.

        Args:
            base_url: API URL. Defaults to PRAGMA_API_URL env var or https://api.pragmatiks.io.
            timeout: Request timeout in seconds.
            auth_token: Bearer token. Omit for auto-discovery, pass None to disable auth.
            context: Named context for token lookup (e.g., 'production').
            require_auth: Raise if no token can be discovered.
            upload_transport: Transport that sends wheel and file uploads to their
                signed storage addresses, bypassing the API client so no API
                credentials reach storage and no address is logged; closes
                with this client. Defaults to a plain ``httpx.HTTPTransport``,
                which applies no proxy from the environment.

        Raises:
            ValueError: If require_auth is True and no token is found.
        """  # noqa: DOC502
        super().__init__(base_url, timeout, auth_token, context, require_auth)
        self.http_client = httpx.Client(base_url=self.base_url, timeout=self.timeout, auth=self.auth)
        self.upload_transport = upload_transport or httpx.HTTPTransport()

    def __enter__(self):
        """Enter context manager.

        Returns:
            Self for use in with statement.
        """
        return self

    def __exit__(self, _exc_type, _exc_val, _exc_tb):
        """Exit context manager and close client."""
        self.close()

    def close(self):
        """Close the API client and the upload transport, the transport even when closing the client fails."""
        try:
            self.http_client.close()
        finally:
            self.upload_transport.close()

    def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_data: Any | None = None,
        **kwargs: Any,
    ) -> Any:
        """Make an HTTP request to the Pragma API.

        Args:
            method: HTTP method, such as GET or POST.
            path: API path relative to the client's base URL.
            params: Query parameters.
            json_data: Body sent as JSON.
            **kwargs: Forwarded to the httpx client's request.

        Returns:
            Parsed JSON response, raw text, or None for 204 responses.

        Raises:
            httpx.HTTPStatusError: If the API returns an error response.
        """  # noqa: DOC502
        response = self.http_client.request(
            method=method,
            url=path,
            params=params,
            json=json_data,
            **kwargs,
        )

        response.raise_for_status()
        if response.status_code == 204:
            return None
        if response.headers.get("content-type") == "application/json":
            return response.json()
        return response.text

    def is_healthy(self) -> bool:
        """Check if the Pragma API is healthy.

        Returns:
            True if API returns healthy status, False otherwise.
        """
        try:
            response = self.request("GET", "/health")
            return response.get("status") == "ok"
        except httpx.HTTPError:
            return False

    def get_me(self) -> UserInfo:
        """Get current authenticated user information.

        Returns:
            UserInfo with user ID, email, organization ID and name.
        """
        response = self.request("GET", "/auth/me")
        return UserInfo.model_validate(response)

    def project(self, project_id: str) -> ProjectResources:
        """Build a project-scoped resource handle.

        Resource operations live under the returned handle: the ``project_id``
        is interpolated into all request paths and validated against every
        resource submitted through :meth:`ProjectResources.apply_resource`.

        Args:
            project_id: Project identifier to scope operations to.

        Returns:
            :class:`ProjectResources` bound to this client.

        Raises:
            InvalidResourceIdentityError: If ``project_id`` is empty, contains
                the reserved ``::`` separator, or has control characters.
        """  # noqa: DOC502
        return ProjectResources(self, project_id)

    def list_projects(self) -> list[Project]:
        """List projects visible to the current caller.

        Returns:
            Projects owned by the caller's organization. Private projects
            are never returned.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        response = self.request("GET", "/projects")
        return [Project.model_validate(item) for item in response]

    def get_project(self, project_id: str) -> ProjectDetail:
        """Fetch a single project by ID.

        Args:
            project_id: Project identifier.

        Returns:
            The project with metadata and, while it is deleting, the
            resources its deletion waits for.

        Raises:
            httpx.HTTPStatusError: If the project is not found, including
                once its deletion completes, or the request fails.
        """  # noqa: DOC502
        response = self.request("GET", f"/projects/{quote(project_id, safe='')}")
        return ProjectDetail.model_validate(response)

    def create_project(self, request: CreateProjectRequest) -> Project:
        """Create a new project.

        Args:
            request: Project creation payload.

        Returns:
            The newly created project.

        Raises:
            httpx.HTTPStatusError: If creation fails.
        """  # noqa: DOC502
        response = self.request("POST", "/projects", json_data=request.model_dump(exclude_none=True))
        return Project.model_validate(response)

    def update_project(self, project_id: str, request: UpdateProjectRequest) -> Project:
        """Update project metadata.

        Args:
            project_id: Project identifier.
            request: Fields to update. Only ``name`` may change.

        Returns:
            The updated project.

        Raises:
            httpx.HTTPStatusError: If the project is not found or the update fails.
        """  # noqa: DOC502
        response = self.request(
            "PATCH",
            f"/projects/{quote(project_id, safe='')}",
            json_data=request.model_dump(exclude_none=True),
        )
        return Project.model_validate(response)

    def delete_project(
        self,
        project_id: str,
        request: DeleteProjectRequest | None = None,
        *,
        dry_run: bool = False,
    ) -> ProjectDeletionResponse:
        """Delete a project and every resource in it, tearing down what is provisioned.

        The project turns ``deleting`` and is removed once every resource in
        it is deleted; :meth:`get_project` answers 404 from then on. A delete
        of a project already deleting changes nothing and reaches no
        resources.

        Args:
            project_id: Project identifier to delete.
            request: Confirmation payload carrying the project's name;
                required for a delete. A dry run sends no body, so it is
                neither needed nor sent.
            dry_run: Preview the deletion and its impact without changing
                anything.

        Returns:
            The project as the deletion left it, or its untouched state on a
            dry run, with the resources the deletion reaches.

        Raises:
            ValueError: If a delete that is not a dry run carries no
                ``request``; nothing is sent.
            httpx.HTTPStatusError: If the confirmation of a delete does not
                match the project's name, the project is not found, or the
                request otherwise fails.
        """  # noqa: DOC502
        path = f"/projects/{quote(project_id, safe='')}"

        if dry_run:
            response = self.request("DELETE", path, params={"dry_run": True})
            return ProjectDeletionResponse.model_validate(response)

        if request is None:
            raise ValueError("A project delete needs a DeleteProjectRequest carrying the project's name.")

        response = self.request("DELETE", path, params={"dry_run": False}, json_data=request.model_dump())
        return ProjectDeletionResponse.model_validate(response)

    def list_resource_schemas(self, provider: str | None = None) -> list[ResourceSchema]:
        """List available resource schemas from deployed providers.

        Args:
            provider: Filter by provider name.

        Returns:
            List of resource schemas containing provider, resource, schema, description.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        params = {}
        if provider:
            params["provider"] = provider
        response = self.request("GET", "/resources/schemas", params=params)
        return [ResourceSchema.model_validate(item) for item in response]

    def list_providers(
        self,
        query: str | None = None,
        scope: ProviderScope | str | None = None,
        tags: list[str] | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> PaginatedResponse[Provider]:
        """Browse and search the provider catalog.

        Args:
            query: Search query string.
            scope: Filter by provider scope (e.g. 'public', 'tenant').
            tags: Filter by tags.
            limit: Maximum number of results.
            offset: Pagination offset.

        Returns:
            Paginated list of providers.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        params: dict = {"limit": limit, "offset": offset}

        if query is not None:
            params["q"] = query

        if scope is not None:
            params["scope"] = scope

        if tags is not None:
            params["tags"] = tags

        response = self.request("GET", "/providers", params=params)
        return PaginatedResponse[Provider].model_validate(response)

    def get_provider(self, provider_name: str) -> Provider:
        """Get provider info.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Returns:
            Provider metadata.

        Raises:
            httpx.HTTPStatusError: If provider not found or request fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = self.request("GET", f"/providers/{path}")
        return Provider.model_validate(response)

    def list_provider_versions(self, provider_name: str) -> list[ProviderVersion]:
        """List all versions of a provider.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Returns:
            List of provider versions.

        Raises:
            httpx.HTTPStatusError: If provider not found or request fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = self.request("GET", f"/providers/{path}/versions")
        return [ProviderVersion.model_validate(item) for item in response]

    def get_provider_version(self, provider_name: str, version: str) -> ProviderVersion:
        """Get one version of a provider, in any status.

        A version still being admitted, or one that failed admission, is
        visible to the organization that published it, so a publisher can
        follow its own version from ``awaiting_wheel`` to ``published`` or
        ``failed``.

        Args:
            provider_name: Namespaced provider name ('org/name').
            version: Version string, such as ``"2.0.0"``.

        Returns:
            The version in whatever status it is in.

        Raises:
            httpx.HTTPStatusError: If the version is not found or visible, or
                the request fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = self.request("GET", f"/providers/{path}/versions/{quote(version, safe='')}")
        return ProviderVersion.model_validate(response)

    def update_provider(self, provider_name: str, metadata: dict[str, Any]) -> Provider:
        """Update provider metadata.

        Args:
            provider_name: Namespaced provider name ('org/name').
            metadata: Fields to update (e.g. display_name, description, tags).

        Returns:
            Updated provider.

        Raises:
            httpx.HTTPStatusError: If provider not found or update fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = self.request("PATCH", f"/providers/{path}", json_data=metadata)
        return Provider.model_validate(response)

    def delete_provider(self, provider_name: str) -> None:
        """Delete a provider from the catalog.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Raises:
            httpx.HTTPStatusError: If provider not found or deletion fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        self.request("DELETE", f"/providers/{path}")

    def declare_provider_version(self, declaration: ProviderVersionDeclaration) -> DeclaredProviderVersion:
        """Declare a provider version before uploading its wheel.

        Sends the declaration to ``POST /providers/publish``. The wheel's
        ``pragma.provider`` entry point names the provider and its core
        metadata carries the version; the wheel must already be renamed to
        the organization's distribution name, as
        :func:`~pragma_sdk.wheel_rename.rename_provider_wheel` renames it. A
        new declaration answers HTTP 201 with the version ``awaiting_wheel``;
        a declaration identical to the one already in flight answers HTTP 200
        with that version, in whatever status it is in. Either carries
        ``wheel_upload`` while the version is ``awaiting_wheel``.

        Args:
            declaration: What the wheel claims, as
                :func:`~pragma_sdk.wheel.read_wheel_declaration`
                reads it.

        Returns:
            The declared version, with the address to upload its wheel to
            while it is ``awaiting_wheel``.

        Raises:
            httpx.HTTPStatusError: If the API refuses the declaration; the
                response body's ``detail`` says why and what to change. A 503
                leaves the version ``awaiting_wheel``; declaring again answers
                with a fresh upload address.
            pydantic.ValidationError: If the answer is not a declared
                version, such as when its upload address is not an ``http``
                or ``https`` URL with a host or carries a header httpx cannot
                send; the error shows the address as
                :class:`~pragma_sdk.models.UploadAddress` describes.
        """  # noqa: DOC502
        response = self.request("POST", "/providers/publish", json_data=declaration.model_dump(mode="json"))
        return DeclaredProviderVersion.model_validate(response)

    def upload_provider_wheel(self, wheel_upload: UploadAddress, wheel_path: Path | str) -> UploadOutcome:
        """Upload the wheel of a declared provider version straight to storage.

        Streams the wheel as the body of one ``PUT`` to the signed address,
        with the address's headers unchanged and no API credentials, through
        the upload transport, so the address's signed query, its signature,
        is neither logged nor carried by an error's message or attributes;
        a traceback's frame locals still hold it. The whole wheel must reach
        storage before the address's ``expires_at``. Storage answering HTTP
        412 means the wheel is already stored under this address, which
        counts as uploaded. The platform then records the version ``staged``
        and admits it, ending it ``published`` or ``failed``; follow it with
        :meth:`get_provider_version`.

        Args:
            wheel_upload: The declared version's ``wheel_upload``.
            wheel_path: Path to the declared ``.whl``. Streamed from disk,
                never read fully into memory.

        Returns:
            Whether this upload stored the wheel or found it already stored.

        Raises:
            OSError: If the wheel cannot be read.
            UploadExpiredError: If the address expired before storage
                received the whole wheel; publish the wheel again for a fresh
                address.
            UploadError: If storage refuses the upload otherwise; it
                carries the HTTP status, storage's error code and request id,
                never the address.
            httpx.TransportError: If the upload cannot reach storage or a
                connect, write or read takes longer than
                :data:`~pragma_sdk.storage_upload.UPLOAD_TIMEOUT_SECONDS`;
                its request carries the address without its signed query.
        """  # noqa: DOC502
        return upload_wheel(self.upload_transport, wheel_upload, wheel_path)

    def publish_provider_version(
        self,
        wheel_path: Path | str,
        *,
        changelog: str | None = None,
    ) -> ProviderVersion:
        """Publish a provider wheel under the caller's organization's distribution name.

        The wheel is renamed as
        :func:`~pragma_sdk.wheel_rename.rename_provider_wheel` renames it,
        then declared, and uploaded while the version is ``awaiting_wheel``.
        A wheel without exactly one ``pragma.provider`` entry point is
        declared unchanged for the API to judge. The renamed copy is written
        to a directory of its own in the system's temporary directory, which
        ``TMPDIR`` names, so that directory must hold a copy the size of the
        wheel; removing the copy is best effort and never fails a publish
        whose declaration and upload succeeded, and what cannot be removed is
        logged as a warning. An error the upload raises carries a note naming
        the declared provider, as ``prefix/name``, its version and the
        publish operation; the note is one of the error's ``__notes__``,
        which a traceback and a logger given the exception show, and
        ``str()`` does not. The caller's organization is read from the API
        before the wheel is opened, so a missing or unreadable wheel surfaces
        only once that read succeeds.

        Args:
            wheel_path: Path to the built ``.whl`` to publish.
            changelog: Optional release notes for this version.

        Returns:
            The version as declared, without its upload address or the
            upload's :class:`~pragma_sdk.models.UploadOutcome`; a caller
            needing the outcome runs :meth:`declare_provider_version` and
            :meth:`upload_provider_wheel` itself. Its status is the
            declaration's: an upload does not change it, since the platform
            records the version ``staged`` only once it finds the wheel in
            storage. Poll :meth:`get_provider_version` for the current status.

        Raises:
            OSError: If the file cannot be opened, such as when it does not
                exist or is not readable.
            RenamedWheelWriteError: If the renamed copy of the wheel, or the
                temporary directory it is written to, cannot be written.
            ValueError: If the wheel cannot be renamed or declared, as
                :func:`~pragma_sdk.wheel_rename.rename_provider_wheel` and
                :func:`~pragma_sdk.wheel.read_wheel_declaration` describe, or
                the declaration's answer is not a declared version, the
                :class:`pydantic.ValidationError` that
                :meth:`declare_provider_version` describes.
            WheelExpansionLimitError: If the wheel's members expand past the
                platform's limit.
            zipfile.BadZipFile: If the file is not a readable zip archive, or
                reading the archive or a member fails, whatever the cause: a
                damaged directory or header, a CRC mismatch, a corrupt or
                truncated compressed stream, an encrypted member, or a
                compression method other than stored or deflate.
            httpx.HTTPStatusError: If the API refuses to name the caller's
                organization or refuses the declaration; the response body's
                ``detail`` says why and what to change.
            UploadError: If storage refuses the upload, as
                :meth:`upload_provider_wheel` describes.
            httpx.TransportError: If the API or storage cannot be reached.
        """  # noqa: DOC502
        organization = self.get_current_organization()

        with temporary_renamed_wheel_directory() as renamed_wheel_directory:
            renamed_path = rename_provider_wheel(wheel_path, organization.slug, renamed_wheel_directory)
            declaration = read_wheel_declaration(renamed_path, changelog)
            version = self.declare_provider_version(declaration)

            if version.wheel_upload is not None:
                with noting_declared_version(version):
                    self.upload_provider_wheel(version.wheel_upload, renamed_path)

        return build_version_without_upload_address(version)

    def install_provider(
        self,
        provider_name: str,
        version: str | None = None,
        config: dict[str, str] | None = None,
    ) -> ProviderInstallation:
        """Install a provider from the catalog, or install a failed installation again.

        Args:
            provider_name: Namespaced provider name ('org/name').
            version: Specific version to install. ``None`` installs the
                latest published version on a first install, and the
                failed installation's stored version (its
                ``operation_version``) when it is installed again.
            config: Key-value pairs passed as environment variables
                only to this provider.

        Returns:
            Installed provider info.

        Raises:
            httpx.HTTPStatusError: If installation fails.
        """  # noqa: DOC502
        validate_provider_name(provider_name)
        data: dict = {"provider_name": provider_name}

        if version is not None:
            data["version"] = version

        if config is not None:
            data["config"] = config

        response = self.request("POST", "/providers/install", json_data=data)
        return ProviderInstallation.model_validate(response)

    def list_installations(self) -> list[ProviderInstallation]:
        """List installed providers for the current tenant.

        Returns:
            List of provider installations.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        response = self.request("GET", "/providers/installed")
        return [ProviderInstallation.model_validate(item) for item in response]

    def uninstall_provider(self, provider_name: str) -> None:
        """Queue an uninstall of an installed provider.

        The uninstall deletes every resource of the provider: the provider
        tears each one down, and once every one is deleted the provider is
        stopped and the installation removed. While it waits, the
        installation is ``deleting`` and its ``blockers`` in
        ``list_installations`` name the resources it waits for. Uninstalling
        an installation already ``deleting`` changes nothing, except that one
        whose provider could not start to tear down its resources is started
        again.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Raises:
            httpx.HTTPStatusError: If uninstall fails, such as a 409 when an
                installed provider embeds this one.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        self.request("DELETE", f"/providers/installed/{path}")

    def upgrade_provider(self, provider_name: str, target_version: str | None = None) -> ProviderInstallation:
        """Upgrade an installed provider.

        Args:
            provider_name: Namespaced provider name ('org/name').
            target_version: Target version (latest if None).

        Returns:
            Updated installed provider info.

        Raises:
            httpx.HTTPStatusError: If upgrade fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        data: dict = {}

        if target_version is not None:
            data["version"] = target_version

        response = self.request("POST", f"/providers/installed/{path}/upgrade", json_data=data)
        return ProviderInstallation.model_validate(response)

    def downgrade_provider(self, provider_name: str, target_version: str) -> ProviderInstallation:
        """Downgrade an installed provider to a specific version.

        Args:
            provider_name: Namespaced provider name ('org/name').
            target_version: Target version to downgrade to.

        Returns:
            Updated installed provider info.

        Raises:
            ValueError: If target_version is empty or whitespace.
            httpx.HTTPStatusError: If downgrade fails.
        """  # noqa: DOC502
        if not target_version.strip():
            raise ValueError("target_version must be a non-empty version string")

        path = validate_provider_name(provider_name)
        data: dict = {"target_version": target_version}

        response = self.request("POST", f"/providers/installed/{path}/downgrade", json_data=data)
        return ProviderInstallation.model_validate(response)

    def list_provider_history(self, provider_name: str) -> list[ProviderInstallationEvent]:
        """List the history of an installed provider, newest first.

        The history keeps 30 days of transitions and outlives an uninstall.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Returns:
            History entries, newest first; empty when the provider has none.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = self.request("GET", f"/providers/installed/{path}/history")
        return [ProviderInstallationEvent.model_validate(item) for item in response]

    def get_current_organization(self) -> Organization:
        """Get the organization the authenticated caller belongs to.

        Returns:
            The caller's organization, resolved server-side from the
            authenticated session.

        Raises:
            httpx.HTTPStatusError: If the caller is unauthenticated or the
                request fails.
        """  # noqa: DOC502
        response = self.request("GET", "/organizations/me")
        return Organization.model_validate(response)

    def get_current_organization_status(self) -> OrganizationStatusResponse:
        """Get the status of the caller's organization.

        Answers in every status, ``deleting`` and ``deleted`` included, so it
        is safe to poll.

        Returns:
            The organization's stored status and slug, with the reason
            setting it up failed under ``bootstrap_failed`` and the
            resources deletion waits for under ``deleting``;
            ``bootstrapping`` with no slug while no organization record
            exists yet.

        Raises:
            httpx.HTTPStatusError: If the caller is unauthenticated or the
                request fails.
        """  # noqa: DOC502
        response = self.request("GET", "/organizations/me/status")
        return OrganizationStatusResponse.model_validate(response)

    def delete_organization(self, slug: str) -> None:
        """Delete the caller's organization, with every project, resource and provider installation in it.

        Only an organization admin can delete it, and only once it is
        ``ready`` or ``bootstrap_failed``. Deletion cannot be cancelled: the
        organization is ``deleting`` once this returns, and
        :meth:`get_current_organization_status` reports what it waits for
        until it is ``deleted``.

        Args:
            slug: The organization's slug, confirming which organization is
                deleted.

        Raises:
            httpx.HTTPStatusError: 400 when ``slug`` is not the
                organization's slug, 403 for a caller who is not an
                organization admin, 409 while the organization is still
                being set up or is already being deleted, 410 once it is
                deleted, or any other failed request.
        """  # noqa: DOC502
        self.request("DELETE", "/organizations/me", json_data={"slug": slug})

    def list_organization_members(self) -> list[OrganizationMember]:
        """List the members of the caller's organization.

        Only a signed-in user can list members; an API key is refused.

        Returns:
            Every member of the caller's organization with its role.

        Raises:
            httpx.HTTPStatusError: 403 for an API key, 503 when membership
                details are temporarily unavailable (try again later), or
                any other failed request.
        """  # noqa: DOC502
        response = self.request("GET", "/organizations/me/members")
        return [OrganizationMember.model_validate(item) for item in response]

    def update_organization_member_role(self, user_id: str, role: MemberRole) -> OrganizationMember:
        """Update the role of a member of the caller's organization.

        Only an organization admin signed in as a user can update roles.

        Args:
            user_id: Pragmatiks user ID of the member.
            role: Role the member holds once the change is applied.

        Returns:
            The member with its updated role.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a caller who is not
                an admin, 404 when no such member belongs to the
                organization, 409 when the change would leave the
                organization without an admin, 503 when membership details
                are temporarily unavailable, or any other failed request.
        """  # noqa: DOC502
        response = self.request(
            "PATCH",
            f"/organizations/me/members/{quote(user_id, safe='')}",
            json_data={"role": role.value},
        )
        return OrganizationMember.model_validate(response)

    def delete_organization_member(self, user_id: str) -> None:
        """Delete a membership of the caller's organization.

        An admin can delete any membership; any member can delete their own,
        which leaves the organization.

        Args:
            user_id: Pragmatiks user ID of the member.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a non-admin
                deleting another member, 404 when no such member belongs to
                the organization, 409 when the deletion would leave the
                organization without an admin, 503 when membership details
                are temporarily unavailable, or any other failed request.
        """  # noqa: DOC502
        self.request("DELETE", f"/organizations/me/members/{quote(user_id, safe='')}")

    def create_api_key(self, name: str) -> CreatedApiKey:
        """Create an API key for the caller's organization.

        Only an organization admin signed in as a user can create keys. The
        returned secret is the only copy Pragmatiks ever hands out: store it
        immediately, because it cannot be retrieved again.

        Args:
            name: Human-readable label for the key, unique within the
                organization for good: a revoked key keeps its name.

        Returns:
            The created key with its one-time secret.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a caller who is not
                an admin, 409 when the organization already has, or once
                had, a key with this name, or any other failed request.
        """  # noqa: DOC502
        response = self.request("POST", "/api-keys", json_data={"name": name})
        return CreatedApiKey.model_validate(response)

    def list_api_keys(self) -> list[ApiKey]:
        """List the active API keys of the caller's organization.

        Any member, and an API key, can list keys; secrets are never
        included.

        Returns:
            The organization's active API keys.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        response = self.request("GET", "/api-keys")
        return [ApiKey.model_validate(item) for item in response]

    def revoke_api_key(self, api_key_id: str) -> None:
        """Revoke an API key of the caller's organization.

        Only an organization admin signed in as a user can revoke keys. A
        revoked key stops authenticating and keeps its name.

        Args:
            api_key_id: Identifier of the key to revoke.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a caller who is not
                an admin, 404 when no such key belongs to the organization,
                or any other failed request.
        """  # noqa: DOC502
        self.request("DELETE", f"/api-keys/{quote(api_key_id, safe='')}")

    def delete_account(self) -> None:
        """Delete the signed-in user's Pragmatiks account and every membership it holds.

        Only a signed-in user can delete their account; the account's
        sessions end with it.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a machine token,
                409 when the account is the last admin of an organization,
                503 when membership details are temporarily unavailable, or
                any other failed request.
        """  # noqa: DOC502
        self.request("DELETE", "/accounts/me")


class AsyncPragmaClient(BaseClient):
    """Asynchronous client for the Pragma API.

    Example:
        >>> async with AsyncPragmaClient() as client:
        ...     resources = await client.list_resources(provider="example")
        ...     resource = await client.get_resource("example", "database", "my-db")
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float = 30.0,
        auth_token: str | None | object = ...,
        context: str | None = None,
        require_auth: bool = False,
        upload_transport: httpx.AsyncBaseTransport | None = None,
    ):
        """Initialize the asynchronous Pragma client.

        Args:
            base_url: API URL. Defaults to PRAGMA_API_URL env var or https://api.pragmatiks.io.
            timeout: Request timeout in seconds.
            auth_token: Bearer token. Omit for auto-discovery, pass None to disable auth.
            context: Named context for token lookup (e.g., 'production').
            require_auth: Raise if no token can be discovered.
            upload_transport: Transport that sends wheel and file uploads to their
                signed storage addresses, bypassing the API client so no API
                credentials reach storage and no address is logged; closes
                with this client. Defaults to a plain
                ``httpx.AsyncHTTPTransport``, which applies no proxy from the
                environment.

        Raises:
            ValueError: If require_auth is True and no token is found.
        """  # noqa: DOC502
        super().__init__(base_url, timeout, auth_token, context, require_auth)
        self.http_client = httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout, auth=self.auth)
        self.upload_transport = upload_transport or httpx.AsyncHTTPTransport()

    async def __aenter__(self):
        """Enter async context manager.

        Returns:
            Self for use in async with statement.
        """
        return self

    async def __aexit__(self, _exc_type, _exc_val, _exc_tb):
        """Exit the async context manager, closing the client as :meth:`close` does.

        Args:
            _exc_type: Exception type raised in the block, if any.
            _exc_val: Exception raised in the block, if any.
            _exc_tb: Its traceback, if any.
        """
        await self.close()

    async def close(self):
        """Close the API client and the upload transport, the transport even when closing the client fails."""
        try:
            await self.http_client.aclose()
        finally:
            await self.upload_transport.aclose()

    async def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json_data: Any | None = None,
        **kwargs: Any,
    ) -> Any:
        """Make an HTTP request to the Pragma API.

        Args:
            method: HTTP method, such as GET or POST.
            path: API path relative to the client's base URL.
            params: Query parameters.
            json_data: Body sent as JSON.
            **kwargs: Forwarded to the httpx client's request.

        Returns:
            Parsed JSON response, raw text, or None for 204 responses.

        Raises:
            httpx.HTTPStatusError: If the API returns an error response.
        """  # noqa: DOC502
        response = await self.http_client.request(
            method=method,
            url=path,
            params=params,
            json=json_data,
            **kwargs,
        )

        response.raise_for_status()
        if response.status_code == 204:
            return None
        if response.headers.get("content-type") == "application/json":
            return response.json()
        return response.text

    async def is_healthy(self) -> bool:
        """Check if the Pragma API is healthy.

        Returns:
            True if API returns healthy status, False otherwise.
        """
        try:
            response = await self.request("GET", "/health")
            return response.get("status") == "ok"
        except httpx.HTTPError:
            return False

    async def get_me(self) -> UserInfo:
        """Get current authenticated user information.

        Returns:
            UserInfo with user ID, email, organization ID and name.
        """
        response = await self.request("GET", "/auth/me")
        return UserInfo.model_validate(response)

    def project(self, project_id: str) -> AsyncProjectResources:
        """Build a project-scoped async resource handle.

        Args:
            project_id: Project identifier to scope operations to.

        Returns:
            :class:`AsyncProjectResources` bound to this client.

        Raises:
            InvalidResourceIdentityError: If ``project_id`` is empty, contains
                the reserved ``::`` separator, or has control characters.
        """  # noqa: DOC502
        return AsyncProjectResources(self, project_id)

    async def list_projects(self) -> list[Project]:
        """List projects visible to the current caller.

        Returns:
            Projects owned by the caller's organization. Private projects
            are never returned.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        response = await self.request("GET", "/projects")
        return [Project.model_validate(item) for item in response]

    async def get_project(self, project_id: str) -> ProjectDetail:
        """Fetch a single project by ID.

        Args:
            project_id: Project identifier.

        Returns:
            The project with metadata and, while it is deleting, the
            resources its deletion waits for.

        Raises:
            httpx.HTTPStatusError: If the project is not found, including
                once its deletion completes, or the request fails.
        """  # noqa: DOC502
        response = await self.request("GET", f"/projects/{quote(project_id, safe='')}")
        return ProjectDetail.model_validate(response)

    async def create_project(self, request: CreateProjectRequest) -> Project:
        """Create a new project.

        Args:
            request: Project creation payload.

        Returns:
            The newly created project.

        Raises:
            httpx.HTTPStatusError: If creation fails.
        """  # noqa: DOC502
        response = await self.request("POST", "/projects", json_data=request.model_dump(exclude_none=True))
        return Project.model_validate(response)

    async def update_project(self, project_id: str, request: UpdateProjectRequest) -> Project:
        """Update project metadata.

        Args:
            project_id: Project identifier.
            request: Fields to update. Only ``name`` may change.

        Returns:
            The updated project.

        Raises:
            httpx.HTTPStatusError: If the project is not found or the update fails.
        """  # noqa: DOC502
        response = await self.request(
            "PATCH",
            f"/projects/{quote(project_id, safe='')}",
            json_data=request.model_dump(exclude_none=True),
        )
        return Project.model_validate(response)

    async def delete_project(
        self,
        project_id: str,
        request: DeleteProjectRequest | None = None,
        *,
        dry_run: bool = False,
    ) -> ProjectDeletionResponse:
        """Delete a project and every resource in it, tearing down what is provisioned.

        The project turns ``deleting`` and is removed once every resource in
        it is deleted; :meth:`get_project` answers 404 from then on. A delete
        of a project already deleting changes nothing and reaches no
        resources.

        Args:
            project_id: Project identifier to delete.
            request: Confirmation payload carrying the project's name;
                required for a delete. A dry run sends no body, so it is
                neither needed nor sent.
            dry_run: Preview the deletion and its impact without changing
                anything.

        Returns:
            The project as the deletion left it, or its untouched state on a
            dry run, with the resources the deletion reaches.

        Raises:
            ValueError: If a delete that is not a dry run carries no
                ``request``; nothing is sent.
            httpx.HTTPStatusError: If the confirmation of a delete does not
                match the project's name, the project is not found, or the
                request otherwise fails.
        """  # noqa: DOC502
        path = f"/projects/{quote(project_id, safe='')}"

        if dry_run:
            response = await self.request("DELETE", path, params={"dry_run": True})
            return ProjectDeletionResponse.model_validate(response)

        if request is None:
            raise ValueError("A project delete needs a DeleteProjectRequest carrying the project's name.")

        response = await self.request("DELETE", path, params={"dry_run": False}, json_data=request.model_dump())
        return ProjectDeletionResponse.model_validate(response)

    async def list_resource_schemas(self, provider: str | None = None) -> list[ResourceSchema]:
        """List available resource schemas from deployed providers.

        Args:
            provider: Filter by provider name.

        Returns:
            List of resource schemas containing provider, resource, schema, description.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        params = {}
        if provider:
            params["provider"] = provider
        response = await self.request("GET", "/resources/schemas", params=params)
        return [ResourceSchema.model_validate(item) for item in response]

    async def list_providers(
        self,
        query: str | None = None,
        scope: ProviderScope | str | None = None,
        tags: list[str] | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> PaginatedResponse[Provider]:
        """Browse and search the provider catalog.

        Args:
            query: Search query string.
            scope: Filter by provider scope (e.g. 'public', 'tenant').
            tags: Filter by tags.
            limit: Maximum number of results.
            offset: Pagination offset.

        Returns:
            Paginated list of providers.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        params: dict = {"limit": limit, "offset": offset}

        if query is not None:
            params["q"] = query

        if scope is not None:
            params["scope"] = scope

        if tags is not None:
            params["tags"] = tags

        response = await self.request("GET", "/providers", params=params)
        return PaginatedResponse[Provider].model_validate(response)

    async def get_provider(self, provider_name: str) -> Provider:
        """Get provider info.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Returns:
            Provider metadata.

        Raises:
            httpx.HTTPStatusError: If provider not found or request fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = await self.request("GET", f"/providers/{path}")
        return Provider.model_validate(response)

    async def list_provider_versions(self, provider_name: str) -> list[ProviderVersion]:
        """List all versions of a provider.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Returns:
            List of provider versions.

        Raises:
            httpx.HTTPStatusError: If provider not found or request fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = await self.request("GET", f"/providers/{path}/versions")
        return [ProviderVersion.model_validate(item) for item in response]

    async def get_provider_version(self, provider_name: str, version: str) -> ProviderVersion:
        """Async mirror of :meth:`PragmaClient.get_provider_version`.

        Args:
            provider_name: Namespaced provider name ('org/name').
            version: Version string, such as ``"2.0.0"``.

        Returns:
            The version in whatever status it is in.

        Raises:
            httpx.HTTPStatusError: If the version is not found or visible, or
                the request fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = await self.request("GET", f"/providers/{path}/versions/{quote(version, safe='')}")
        return ProviderVersion.model_validate(response)

    async def update_provider(self, provider_name: str, metadata: dict[str, Any]) -> Provider:
        """Update provider metadata.

        Args:
            provider_name: Namespaced provider name ('org/name').
            metadata: Fields to update (e.g. display_name, description, tags).

        Returns:
            Updated provider.

        Raises:
            httpx.HTTPStatusError: If provider not found or update fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = await self.request("PATCH", f"/providers/{path}", json_data=metadata)
        return Provider.model_validate(response)

    async def delete_provider(self, provider_name: str) -> None:
        """Delete a provider from the catalog.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Raises:
            httpx.HTTPStatusError: If provider not found or deletion fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        await self.request("DELETE", f"/providers/{path}")

    async def declare_provider_version(self, declaration: ProviderVersionDeclaration) -> DeclaredProviderVersion:
        """Async mirror of :meth:`PragmaClient.declare_provider_version`.

        Args:
            declaration: What the wheel claims, as
                :func:`~pragma_sdk.wheel.read_wheel_declaration`
                reads it.

        Returns:
            The declared version, with the address to upload its wheel to
            while it is ``awaiting_wheel``.

        Raises:
            httpx.HTTPStatusError: If the API refuses the declaration; the
                response body's ``detail`` says why and what to change. A 503
                leaves the version ``awaiting_wheel``; declaring again answers
                with a fresh upload address.
            pydantic.ValidationError: If the answer is not a declared
                version, such as when its upload address is not an ``http``
                or ``https`` URL with a host or carries a header httpx cannot
                send; the error shows the address as
                :class:`~pragma_sdk.models.UploadAddress` describes.
        """  # noqa: DOC502
        response = await self.request("POST", "/providers/publish", json_data=declaration.model_dump(mode="json"))
        return DeclaredProviderVersion.model_validate(response)

    async def upload_provider_wheel(self, wheel_upload: UploadAddress, wheel_path: Path | str) -> UploadOutcome:
        """Async mirror of :meth:`PragmaClient.upload_provider_wheel`.

        Args:
            wheel_upload: The declared version's ``wheel_upload``.
            wheel_path: Path to the declared ``.whl``. Streamed from disk,
                never read fully into memory.

        Returns:
            Whether this upload stored the wheel or found it already stored.

        Raises:
            OSError: If the wheel cannot be read.
            UploadExpiredError: If the address expired before storage
                received the whole wheel; publish the wheel again for a fresh
                address.
            UploadError: If storage refuses the upload otherwise; it
                carries the HTTP status, storage's error code and request id,
                never the address.
            httpx.TransportError: If the upload cannot reach storage or a
                connect, write or read takes longer than
                :data:`~pragma_sdk.storage_upload.UPLOAD_TIMEOUT_SECONDS`;
                its request carries the address without its signed query.
        """  # noqa: DOC502
        return await upload_wheel_async(self.upload_transport, wheel_upload, wheel_path)

    async def publish_provider_version(
        self,
        wheel_path: Path | str,
        *,
        changelog: str | None = None,
    ) -> ProviderVersion:
        """Async mirror of :meth:`PragmaClient.publish_provider_version`.

        File work runs off the event loop; a cancelled publish, however often
        it is cancelled, raises only after its file work has stopped and the
        renamed copy has been removed. Under an anyio cancel scope the event
        loop stays busy while that file work finishes, as
        :func:`~pragma_sdk.blocking.run_in_worker_thread` notes.

        Args:
            wheel_path: Path to the built ``.whl`` to publish.
            changelog: Optional release notes for this version.

        Returns:
            The version as declared, without its upload address or the
            upload's :class:`~pragma_sdk.models.UploadOutcome`; a caller
            needing the outcome runs :meth:`declare_provider_version` and
            :meth:`upload_provider_wheel` itself. Its status is the
            declaration's: an upload does not change it, since the platform
            records the version ``staged`` only once it finds the wheel in
            storage. Poll :meth:`get_provider_version` for the current status.

        Raises:
            OSError: If the file cannot be opened, such as when it does not
                exist or is not readable.
            RenamedWheelWriteError: If the renamed copy of the wheel, or the
                temporary directory it is written to, cannot be written.
            ValueError: If the wheel cannot be renamed or declared, as
                :func:`~pragma_sdk.wheel_rename.rename_provider_wheel` and
                :func:`~pragma_sdk.wheel.read_wheel_declaration` describe, or
                the declaration's answer is not a declared version, the
                :class:`pydantic.ValidationError` that
                :meth:`declare_provider_version` describes.
            WheelExpansionLimitError: If the wheel's members expand past the
                platform's limit.
            zipfile.BadZipFile: If the file is not a readable zip archive, or
                reading the archive or a member fails, whatever the cause: a
                damaged directory or header, a CRC mismatch, a corrupt or
                truncated compressed stream, an encrypted member, or a
                compression method other than stored or deflate.
            httpx.HTTPStatusError: If the API refuses to name the caller's
                organization or refuses the declaration; the response body's
                ``detail`` says why and what to change.
            UploadError: If storage refuses the upload, as
                :meth:`PragmaClient.upload_provider_wheel` describes.
            httpx.TransportError: If the API or storage cannot be reached.
        """  # noqa: DOC502
        organization = await self.get_current_organization()

        async with temporary_renamed_wheel_directory_async() as renamed_wheel_directory:
            renamed_path = await run_in_worker_thread(
                rename_provider_wheel, wheel_path, organization.slug, renamed_wheel_directory
            )
            declaration = await run_in_worker_thread(read_wheel_declaration, renamed_path, changelog)
            version = await self.declare_provider_version(declaration)

            if version.wheel_upload is not None:
                with noting_declared_version(version):
                    await self.upload_provider_wheel(version.wheel_upload, renamed_path)

        return build_version_without_upload_address(version)

    async def install_provider(
        self,
        provider_name: str,
        version: str | None = None,
        config: dict[str, str] | None = None,
    ) -> ProviderInstallation:
        """Install a provider from the catalog, or install a failed installation again.

        Args:
            provider_name: Namespaced provider name ('org/name').
            version: Specific version to install. ``None`` installs the
                latest published version on a first install, and the
                failed installation's stored version (its
                ``operation_version``) when it is installed again.
            config: Key-value pairs passed as environment variables
                only to this provider.

        Returns:
            Installed provider info.

        Raises:
            httpx.HTTPStatusError: If installation fails.
        """  # noqa: DOC502
        validate_provider_name(provider_name)
        data: dict = {"provider_name": provider_name}

        if version is not None:
            data["version"] = version

        if config is not None:
            data["config"] = config

        response = await self.request("POST", "/providers/install", json_data=data)
        return ProviderInstallation.model_validate(response)

    async def list_installations(self) -> list[ProviderInstallation]:
        """List installed providers for the current tenant.

        Returns:
            List of provider installations.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        response = await self.request("GET", "/providers/installed")
        return [ProviderInstallation.model_validate(item) for item in response]

    async def uninstall_provider(self, provider_name: str) -> None:
        """Queue an uninstall of an installed provider.

        The uninstall deletes every resource of the provider: the provider
        tears each one down, and once every one is deleted the provider is
        stopped and the installation removed. While it waits, the
        installation is ``deleting`` and its ``blockers`` in
        ``list_installations`` name the resources it waits for. Uninstalling
        an installation already ``deleting`` changes nothing, except that one
        whose provider could not start to tear down its resources is started
        again.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Raises:
            httpx.HTTPStatusError: If uninstall fails, such as a 409 when an
                installed provider embeds this one.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        await self.request("DELETE", f"/providers/installed/{path}")

    async def upgrade_provider(self, provider_name: str, target_version: str | None = None) -> ProviderInstallation:
        """Upgrade an installed provider.

        Args:
            provider_name: Namespaced provider name ('org/name').
            target_version: Target version (latest if None).

        Returns:
            Updated installed provider info.

        Raises:
            httpx.HTTPStatusError: If upgrade fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        data: dict = {}

        if target_version is not None:
            data["version"] = target_version

        response = await self.request("POST", f"/providers/installed/{path}/upgrade", json_data=data)
        return ProviderInstallation.model_validate(response)

    async def downgrade_provider(self, provider_name: str, target_version: str) -> ProviderInstallation:
        """Downgrade an installed provider to a specific version.

        Args:
            provider_name: Namespaced provider name ('org/name').
            target_version: Target version to downgrade to.

        Returns:
            Updated installed provider info.

        Raises:
            ValueError: If target_version is empty or whitespace.
            httpx.HTTPStatusError: If downgrade fails.
        """  # noqa: DOC502
        if not target_version.strip():
            raise ValueError("target_version must be a non-empty version string")

        path = validate_provider_name(provider_name)
        data: dict = {"target_version": target_version}

        response = await self.request("POST", f"/providers/installed/{path}/downgrade", json_data=data)
        return ProviderInstallation.model_validate(response)

    async def list_provider_history(self, provider_name: str) -> list[ProviderInstallationEvent]:
        """List the history of an installed provider, newest first.

        The history keeps 30 days of transitions and outlives an uninstall.

        Args:
            provider_name: Namespaced provider name ('org/name').

        Returns:
            History entries, newest first; empty when the provider has none.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        path = validate_provider_name(provider_name)
        response = await self.request("GET", f"/providers/installed/{path}/history")
        return [ProviderInstallationEvent.model_validate(item) for item in response]

    async def get_current_organization(self) -> Organization:
        """Get the organization the authenticated caller belongs to.

        Returns:
            The caller's organization, resolved server-side from the
            authenticated session.

        Raises:
            httpx.HTTPStatusError: If the caller is unauthenticated or the
                request fails.
        """  # noqa: DOC502
        response = await self.request("GET", "/organizations/me")
        return Organization.model_validate(response)

    async def get_current_organization_status(self) -> OrganizationStatusResponse:
        """Get the status of the caller's organization.

        Answers in every status, ``deleting`` and ``deleted`` included, so it
        is safe to poll.

        Returns:
            The organization's stored status and slug, with the reason
            setting it up failed under ``bootstrap_failed`` and the
            resources deletion waits for under ``deleting``;
            ``bootstrapping`` with no slug while no organization record
            exists yet.

        Raises:
            httpx.HTTPStatusError: If the caller is unauthenticated or the
                request fails.
        """  # noqa: DOC502
        response = await self.request("GET", "/organizations/me/status")
        return OrganizationStatusResponse.model_validate(response)

    async def delete_organization(self, slug: str) -> None:
        """Delete the caller's organization, with every project, resource and provider installation in it.

        Only an organization admin can delete it, and only once it is
        ``ready`` or ``bootstrap_failed``. Deletion cannot be cancelled: the
        organization is ``deleting`` once this returns, and
        :meth:`get_current_organization_status` reports what it waits for
        until it is ``deleted``.

        Args:
            slug: The organization's slug, confirming which organization is
                deleted.

        Raises:
            httpx.HTTPStatusError: 400 when ``slug`` is not the
                organization's slug, 403 for a caller who is not an
                organization admin, 409 while the organization is still
                being set up or is already being deleted, 410 once it is
                deleted, or any other failed request.
        """  # noqa: DOC502
        await self.request("DELETE", "/organizations/me", json_data={"slug": slug})

    async def list_organization_members(self) -> list[OrganizationMember]:
        """List the members of the caller's organization.

        Only a signed-in user can list members; an API key is refused.

        Returns:
            Every member of the caller's organization with its role.

        Raises:
            httpx.HTTPStatusError: 403 for an API key, 503 when membership
                details are temporarily unavailable (try again later), or
                any other failed request.
        """  # noqa: DOC502
        response = await self.request("GET", "/organizations/me/members")
        return [OrganizationMember.model_validate(item) for item in response]

    async def update_organization_member_role(self, user_id: str, role: MemberRole) -> OrganizationMember:
        """Update the role of a member of the caller's organization.

        Only an organization admin signed in as a user can update roles.

        Args:
            user_id: Pragmatiks user ID of the member.
            role: Role the member holds once the change is applied.

        Returns:
            The member with its updated role.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a caller who is not
                an admin, 404 when no such member belongs to the
                organization, 409 when the change would leave the
                organization without an admin, 503 when membership details
                are temporarily unavailable, or any other failed request.
        """  # noqa: DOC502
        response = await self.request(
            "PATCH",
            f"/organizations/me/members/{quote(user_id, safe='')}",
            json_data={"role": role.value},
        )
        return OrganizationMember.model_validate(response)

    async def delete_organization_member(self, user_id: str) -> None:
        """Delete a membership of the caller's organization.

        An admin can delete any membership; any member can delete their own,
        which leaves the organization.

        Args:
            user_id: Pragmatiks user ID of the member.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a non-admin
                deleting another member, 404 when no such member belongs to
                the organization, 409 when the deletion would leave the
                organization without an admin, 503 when membership details
                are temporarily unavailable, or any other failed request.
        """  # noqa: DOC502
        await self.request("DELETE", f"/organizations/me/members/{quote(user_id, safe='')}")

    async def create_api_key(self, name: str) -> CreatedApiKey:
        """Create an API key for the caller's organization.

        Only an organization admin signed in as a user can create keys. The
        returned secret is the only copy Pragmatiks ever hands out: store it
        immediately, because it cannot be retrieved again.

        Args:
            name: Human-readable label for the key, unique within the
                organization for good: a revoked key keeps its name.

        Returns:
            The created key with its one-time secret.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a caller who is not
                an admin, 409 when the organization already has, or once
                had, a key with this name, or any other failed request.
        """  # noqa: DOC502
        response = await self.request("POST", "/api-keys", json_data={"name": name})
        return CreatedApiKey.model_validate(response)

    async def list_api_keys(self) -> list[ApiKey]:
        """List the active API keys of the caller's organization.

        Any member, and an API key, can list keys; secrets are never
        included.

        Returns:
            The organization's active API keys.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        response = await self.request("GET", "/api-keys")
        return [ApiKey.model_validate(item) for item in response]

    async def revoke_api_key(self, api_key_id: str) -> None:
        """Revoke an API key of the caller's organization.

        Only an organization admin signed in as a user can revoke keys. A
        revoked key stops authenticating and keeps its name.

        Args:
            api_key_id: Identifier of the key to revoke.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a caller who is not
                an admin, 404 when no such key belongs to the organization,
                or any other failed request.
        """  # noqa: DOC502
        await self.request("DELETE", f"/api-keys/{quote(api_key_id, safe='')}")

    async def delete_account(self) -> None:
        """Delete the signed-in user's Pragmatiks account and every membership it holds.

        Only a signed-in user can delete their account; the account's
        sessions end with it.

        Raises:
            httpx.HTTPStatusError: 403 for an API key or a machine token,
                409 when the account is the last admin of an organization,
                503 when membership details are temporarily unavailable, or
                any other failed request.
        """  # noqa: DOC502
        await self.request("DELETE", "/accounts/me")

    async def stream_lifecycle_events(self, *, timeout: float | None = None) -> AsyncGenerator[LifecycleEventFrame]:
        """Stream resource lifecycle transitions as they happen.

        Consumes the API's server-sent event stream and yields one frame per
        transition. The stream is scoped to the authenticated organization by
        the API and stays open until the caller stops consuming or the budget
        expires. The budget is checked whenever the API writes, which its
        keepalives guarantee at least every 15 seconds.

        A stream that ends normally says nothing about why: the API closes the
        body cleanly whether it was restarted, lost its backing subscription,
        or the caller was disconnected on purpose. Callers that need continuity
        reconnect or fall back to polling rather than treat the end as final.

        Args:
            timeout: Maximum seconds to keep the stream open; ``0`` or None
                streams forever.

        Yields:
            One frame per resource state transition.

        Raises:
            TimeoutError: If the stream is still open when ``timeout`` expires.
            httpx.ReadTimeout: If the API goes silent for longer than two
                keepalive intervals, meaning the connection died.
            httpx.HTTPStatusError: If the API refuses the stream.
        """  # noqa: DOC502
        loop = asyncio.get_running_loop()
        deadline = compute_deadline(timeout, loop.time())

        async with self.http_client.stream(
            "GET",
            "/events/stream",
            timeout=httpx.Timeout(self.timeout, read=LIFECYCLE_STREAM_READ_TIMEOUT_SECONDS),
        ) as response:
            response.raise_for_status()

            async for line in response.aiter_lines():
                if deadline is not None and loop.time() >= deadline:
                    raise TimeoutError(f"Lifecycle event stream did not close within {timeout}s")

                if line.startswith("data:"):
                    yield LifecycleEventFrame.model_validate_json(line.removeprefix("data:"))


def build_scoped_path(project_id: str, *suffix: str) -> str:
    """Build a project-scoped API path with the project ID URL-encoded.

    Args:
        project_id: Project identifier to interpolate into the path.
        *suffix: Additional path segments appended after ``/resources``.

    Returns:
        URL path rooted at ``/projects/{project_id}/resources``.
    """
    tail = "/".join(suffix)
    return f"/projects/{quote(project_id, safe='')}/resources" + (f"/{tail}" if tail else "")


def build_resource_id(project_id: str, provider: str, resource: str, name: str) -> str:
    """Build the fully-qualified identity of a project's resource.

    Args:
        project_id: Project the resource belongs to.
        provider: Provider that manages the resource.
        resource: Resource type name.
        name: Resource instance name.

    Returns:
        Identity ``{project_id}::{provider}::{resource}::{name}``.
    """
    return f"{project_id}::{provider}::{resource}::{name}"


def build_file_upload_path(project_id: str, name: str) -> str:
    """Build the API path of a project file's upload, with both segments URL-encoded.

    Args:
        project_id: Project the file belongs to.
        name: Name of the file in the project.

    Returns:
        URL path ``/projects/{project_id}/files/{name}/upload``.
    """
    return f"/projects/{quote(project_id, safe='')}/files/{quote(name, safe='')}/upload"


def build_log_query(provider: str, resource: str, name: str, since: datetime | None, tail: int) -> dict[str, Any]:
    """Build the query parameters of a resource logs request.

    Args:
        provider: Provider that manages the resource.
        resource: Resource type name.
        name: Resource instance name.
        since: Only include entries at or after this timezone-aware timestamp, or ``None``.
        tail: Maximum number of recent entries.

    Returns:
        Query parameters for the logs endpoint, with ``since`` as an ISO 8601 string when given.

    Raises:
        ValueError: If ``since`` has no timezone.
    """
    params: dict[str, Any] = {"provider": provider, "resource": resource, "name": name, "tail": tail}

    if since is None:
        return params

    if since.utcoffset() is None:
        raise ValueError("since must be a timezone-aware datetime.")

    params["since"] = since.isoformat()

    return params


def build_log_follow_request(
    project_id: str, provider: str, resource: str, name: str, since: datetime | None, tail: int, timeout: float
) -> dict[str, Any]:
    """Build the arguments of a streamed resource logs request that follows the logs.

    Args:
        project_id: Project the resource belongs to.
        provider: Provider that manages the resource.
        resource: Resource type name.
        name: Resource instance name.
        since: Only include entries at or after this timezone-aware timestamp, or ``None``.
        tail: Maximum number of recent entries.
        timeout: The client's timeout in seconds, kept for every phase but reading.

    Returns:
        Keyword arguments for ``httpx`` ``stream``: method, URL, params and timeout.

    Raises:
        ValueError: If ``since`` has no timezone.
    """  # noqa: DOC502
    return {
        "method": "GET",
        "url": build_scoped_path(project_id, "logs"),
        "params": build_log_query(provider, resource, name, since, tail) | {"follow": "true"},
        "timeout": httpx.Timeout(timeout, read=LOG_FOLLOW_READ_TIMEOUT_SECONDS),
    }


def compute_deadline(timeout: float | None, now: float) -> float | None:
    """Turn a waiting budget into an absolute deadline.

    Args:
        timeout: Seconds to wait; ``0`` or ``None`` means wait forever.
        now: Current reading of the caller's monotonic clock.

    Returns:
        Deadline on the caller's clock, or None when the caller waits forever.
    """
    return now + timeout if timeout else None


def raise_if_resource_failed(resource_id: str, payload: dict[str, Any]) -> None:
    """Turn a FAILED resource payload into an exception.

    Args:
        resource_id: Fully-qualified identity of the polled resource.
        payload: Resource record returned by the last poll.

    Raises:
        ResourceFailedError: If the payload reports the FAILED state.
    """
    if payload.get("lifecycle_state") == LifecycleState.FAILED.value:
        raise ResourceFailedError(
            resource_id=resource_id,
            error=payload.get("error"),
            resource_data=payload,
        )


def raise_if_resource_deleted(resource_id: str, payload: dict[str, Any]) -> None:
    """Turn a DELETED resource payload into an exception.

    Args:
        resource_id: Fully-qualified identity of the polled resource.
        payload: Resource record returned by the last poll.

    Raises:
        ResourceDeletedError: If the payload reports the DELETED state.
    """
    if payload.get("lifecycle_state") == LifecycleState.DELETED.value:
        raise ResourceDeletedError(resource_id=resource_id, resource_data=payload)


def decide_resource_wait(
    resource_id: str,
    payload: dict[str, Any],
    target: LifecycleState,
    *,
    timeout: float | None,
    deadline: float | None,
    now: float,
) -> bool:
    """Decide where a wait for ``target`` stands after one poll of the resource.

    A poll that reports ``target`` ends the wait, even past the deadline.

    Args:
        resource_id: Fully-qualified identity of the polled resource.
        payload: Resource record returned by the poll.
        target: Lifecycle state that ends the wait.
        timeout: Waiting budget the caller gave, named in the timeout message.
        deadline: Deadline from :func:`compute_deadline`, or None when the
            wait never times out.
        now: Current reading of the clock ``deadline`` is on.

    Returns:
        True when the payload reports ``target``; False when the wait polls
        again.

    Raises:
        ResourceFailedError: If the payload reports the FAILED state.
        TimeoutError: If ``deadline`` has passed and the payload reports
            neither state.
    """  # noqa: DOC502
    if payload.get("lifecycle_state") == target.value:
        return True

    raise_if_resource_failed(resource_id, payload)

    if deadline is not None and now >= deadline:
        raise TimeoutError(f"Resource {resource_id} did not reach {target.name} within {timeout}s")

    return False


def decide_deactivation_wait(
    resource_id: str,
    payload: dict[str, Any],
    *,
    timeout: float | None,
    deadline: float | None,
    now: float,
) -> bool:
    """Decide where a wait for a deactivated resource stands after one poll.

    A delete accepted while the resource deactivates takes it over, so it
    ends DELETED instead of DRAFT.

    Args:
        resource_id: Fully-qualified identity of the polled resource.
        payload: Resource record returned by the poll.
        timeout: Waiting budget the caller gave, named in the timeout message.
        deadline: Deadline from :func:`compute_deadline`, or None when the
            wait never times out.
        now: Current reading of the clock ``deadline`` is on.

    Returns:
        True when the payload reports DRAFT; False when the wait polls again.

    Raises:
        ResourceDeletedError: If the payload reports the DELETED state.
        ResourceFailedError: If the payload reports the FAILED state.
        TimeoutError: If ``deadline`` has passed and the payload reports none
            of these states.
    """  # noqa: DOC502
    raise_if_resource_deleted(resource_id, payload)

    return decide_resource_wait(resource_id, payload, LifecycleState.DRAFT, timeout=timeout, deadline=deadline, now=now)


def is_resource_archived(status_code: int, observed: bool) -> bool:
    """Tell whether a failed poll means the resource was archived during the wait.

    A deleted resource is archived after its retention window and stops
    resolving: a 404 after a successful poll of the same wait is that
    archive, while a 404 before any successful poll is a failed lookup.

    Args:
        status_code: HTTP status of the failed poll.
        observed: Whether an earlier poll of the wait returned the resource.

    Returns:
        True for a 404 after a successful poll.
    """
    return observed and status_code == httpx.codes.NOT_FOUND


class ProjectResources:
    """Project-scoped resource operations for :class:`PragmaClient`.

    Holds a reference to the parent client and the target ``project_id``.
    All resource operations are routed under
    ``/projects/{project_id}/resources/...`` so aliased resource identities
    across projects are impossible.

    Cross-project submissions are rejected client-side via
    :class:`ProjectMismatchError` before any network call is made.
    """

    def __init__(self, client: PragmaClient, project_id: str) -> None:
        """Scope the parent client to a specific project.

        Args:
            client: Parent synchronous client.
            project_id: Project identifier to scope operations to.

        Raises:
            InvalidResourceIdentityError: If ``project_id`` is empty, contains
                the reserved ``::`` separator, or has control characters.
        """  # noqa: DOC502
        validate_segment(project_id, "project_id")
        self.client = client
        self._project_id = project_id

    @property
    def project_id(self) -> str:
        """Project identifier this handle is scoped to."""
        return self._project_id

    def declare_file_upload(self, name: str, declaration: FileUploadDeclaration) -> DeclaredFileUpload:
        """Declare an upload of a file of this project and get the address its bytes are sent to.

        Declaring the same size, content type and MD5 again joins the upload
        already declared, being stored or stored, with an address only while
        its bytes have not reached storage. Different content replaces an
        upload not yet being stored. :meth:`upload_file` declares, sends and
        waits in one call.

        Args:
            name: Name of the file in this project.
            declaration: Size, content type and base64 MD5 of the file.

        Returns:
            The upload operation, with the address while there are bytes to send.

        Raises:
            httpx.HTTPStatusError: 409 ``file_upload_in_progress`` while an
                upload of other content for the name is being stored, or 409
                ``file_delete_in_progress`` while the file is being deleted,
                its pragma/file resource deleted, each with ``Retry-After``;
                413 when the size exceeds the maximum file size; 422 for an
                invalid name or declaration; 503 when the address could not
                be prepared, with ``Retry-After``; or any other failed request.
            pydantic.ValidationError: If the answer's upload address is not
                an ``http`` or ``https`` URL with a host, or carries a header
                httpx cannot send.
        """  # noqa: DOC502
        response = self.client.request(
            "POST",
            build_file_upload_path(self._project_id, name),
            json_data=declaration.model_dump(mode="json"),
        )
        return DeclaredFileUpload.model_validate(response)

    def get_file_upload(self, name: str) -> FileUploadProgress:
        """Get where the latest upload of a file of this project stands.

        Args:
            name: Name of the file in this project.

        Returns:
            The upload's operation and outcome; the file's metadata once ``stored``.

        Raises:
            httpx.HTTPStatusError: 404 when no upload of the file is
                recorded, or any other failed request.
        """  # noqa: DOC502
        response = self.client.request("GET", build_file_upload_path(self._project_id, name))
        return FileUploadProgress.model_validate(response)

    def upload_file(self, name: str, source: bytes | Path | BinaryIO, content_type: str) -> FileMetadata:
        """Upload a file into this project, returning once the file exists.

        Reads the source once in chunks to compute its MD5, declares the
        upload, then streams exactly that many bytes as one ``PUT`` straight
        to storage through the upload transport, with no API credentials,
        and waits until the file is stored. Memory holds one chunk at a
        time, whatever the size. Uploading the same content again sends no
        bytes: it joins the upload already declared, being stored or stored.
        An upload of a name that already holds a file replaces it.

        When the call returns, the file exists and a ``pragma://files/<name>``
        reference applied next, from a resource of this project, resolves to it.

        Args:
            name: Name of the file in this project.
            source: The content: bytes held in memory, the path of a regular
                file, or a regular file opened for binary reading, read from
                its start and left open. A file's size is taken when the
                upload starts; bytes it grows by later are not sent.
            content_type: Media type the file is stored and served with, such
                as ``application/pdf``.

        Returns:
            The stored file's metadata.

        Raises:
            TypeError: If the file is opened in text mode.
            ValueError: If the file is not a regular file.
            OSError: If the file cannot be opened or read.
            FileUploadNotStoredError: If the upload ended without storing the
                file: ``changed`` between its hash and its upload, superseded
                by other content, failed, ``expired`` before the whole file
                reached storage, or deleted since; or, ``busy``, another
                upload of the name stayed in storing, or the file's delete
                stayed under way, past the wait. Its
                ``operation_id`` names the upload operation once declared.
            FileUploadPendingError: If the upload showed no progress for
                three minutes; it may still complete, and uploading the same
                content again keeps waiting without sending the bytes again.
            UploadError: If storage refuses the upload otherwise.
            httpx.HTTPStatusError: As :meth:`declare_file_upload` and
                :meth:`get_file_upload` describe.
            pydantic.ValidationError: As :meth:`declare_file_upload` describes.
            httpx.TransportError: If the upload cannot reach storage or a
                connect, write or read takes longer than
                :data:`~pragma_sdk.storage_upload.UPLOAD_TIMEOUT_SECONDS`.
        """  # noqa: DOC502
        with open_upload_source(source) as upload_source:
            with reporting_changed_source(name, None):
                md5 = read_content_md5(upload_source.file, upload_source.size)

            declaration = FileUploadDeclaration(size=upload_source.size, content_type=content_type, md5=md5)
            declared = declare_file_upload_when_free(lambda: self.declare_file_upload(name, declaration), name)

            if declared.upload is not None:
                send_file_upload(
                    self.client.upload_transport, declared.upload, upload_source, name, declared.operation_id
                )

        return wait_file_stored(lambda: self.get_file_upload(name), name, declared.operation_id)

    def list_resources[ResourceT: Resource](
        self,
        provider: str | None = None,
        resource: str | None = None,
        tags: list[str] | None = None,
        health: HealthStatus | None = None,
        *,
        model: type[ResourceT] | None = None,
        reveal: bool = False,
    ) -> list[ResourceT] | list[dict[str, Any]]:
        """List resources in this project with optional filters.

        Args:
            provider: Filter by provider name.
            resource: Filter by resource type.
            tags: Filter by tags (must match all).
            health: Filter by projected health.
            model: Resource subclass for typed response; returns raw dicts if None.
            reveal: Include secret values in the response.

        Returns:
            List of resources as typed instances or raw dicts.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        params: dict[str, Any] = {}
        if provider:
            params["provider"] = provider
        if resource:
            params["resource"] = resource
        if tags:
            params["tags"] = tags
        if health is not None:
            params["health"] = health.value
        if reveal:
            params["reveal"] = "true"

        response = self.client.request("GET", build_scoped_path(self._project_id), params=params)
        if model is not None:
            return [model.model_validate(item) for item in response]
        return response

    def get_resource[ResourceT: Resource](
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        model: type[ResourceT] | None = None,
        reveal: bool = False,
    ) -> ResourceT | dict[str, Any]:
        """Fetch a single resource by coordinates within this project.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            model: Resource subclass for typed response; returns raw dict if None.
            reveal: Include secret values in the response.

        Returns:
            Resource as typed instance or raw dict.

        Raises:
            httpx.HTTPStatusError: If resource not found or request fails.
        """  # noqa: DOC502
        params: dict[str, Any] = {"provider": provider, "resource": resource, "name": name}
        if reveal:
            params["reveal"] = "true"

        response = self.client.request("GET", build_scoped_path(self._project_id, "by-name"), params=params)
        if model is not None:
            return model.model_validate(response)
        return response

    def list_resource_history(self, provider: str, resource: str, name: str) -> list[ResourceHistoryEvent]:
        """List the history of a resource in this project, newest first.

        The history keeps 30 days of transitions, outlives a delete, and shows
        every lifetime of a resource deleted and recreated under the same ID.
        An ID with no history, one that never existed included, returns an
        empty list.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.

        Returns:
            Recorded transitions, newest first.

        Raises:
            httpx.HTTPStatusError: If the project is not found or the request fails.
        """  # noqa: DOC502
        params = {"provider": provider, "resource": resource, "name": name}
        response = self.client.request("GET", build_scoped_path(self._project_id, "history"), params=params)
        return [ResourceHistoryEvent.model_validate(item) for item in response]

    def get_resource_vitals(self, provider: str, resource: str, name: str) -> Vitals:
        """Fetch the vitals a resource's provider reports for it in this project.

        The provider reads them live from the object on each call, so the
        answer reflects the object at the moment of the call.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.

        Returns:
            Vitals the provider reported for the resource.

        Raises:
            httpx.HTTPStatusError: If the resource is not found or not applied yet,
                the provider cannot report its vitals, or the request fails.
        """  # noqa: DOC502
        params = {"provider": provider, "resource": resource, "name": name}
        response = self.client.request("GET", build_scoped_path(self._project_id, "vitals"), params=params)
        return Vitals.model_validate(response)

    def logs(
        self, provider: str, resource: str, name: str, *, since: datetime | None = None, tail: int = 100
    ) -> list[LogEntry]:
        """Fetch a resource's recent log entries from its provider.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            since: Only include entries at or after this timezone-aware timestamp.
            tail: Maximum number of recent entries.

        Returns:
            The log entries the provider reported.

        Raises:
            ValueError: If ``since`` has no timezone.
            httpx.HTTPStatusError: If the resource is not found or not applied yet,
                the provider cannot report its logs, or the request fails.
        """  # noqa: DOC502
        params = build_log_query(provider, resource, name, since, tail)
        response = self.client.request("GET", build_scoped_path(self._project_id, "logs"), params=params)
        return [LogEntry.model_validate(item) for item in response]

    def follow_logs(
        self, provider: str, resource: str, name: str, *, since: datetime | None = None, tail: int = 100
    ) -> Generator[LogFollowEvent]:
        """Stream a resource's log entries as its provider writes them.

        The ``tail`` most recent entries come first, then each new one.
        Delivery is at most once, with no replay. The stream ends with one
        ``end`` or ``error`` event. To stop early, close the generator
        (``close()``, or ``contextlib.closing``); breaking out of a loop
        alone leaves the connection open until the generator is collected.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            since: Only include entries at or after this timezone-aware timestamp.
            tail: Maximum number of recent entries.

        Yields:
            ``entry`` events, then one ``end`` or ``error`` event.

        Raises:
            ValueError: If ``since`` has no timezone.
            httpx.HTTPStatusError: If the API refuses the stream, such as 501
                for a resource type that cannot follow its logs; its response
                body is read, so it carries the API's message.
            httpx.TransportError: If the connection cannot be opened.
            ValidationError: If an event's data is not JSON matching its shape.
            LogFollowInterruptedError: If the connection breaks, goes silent
                past the API's keep-alive interval, or closes without a terminal event.
        """  # noqa: DOC502
        request = build_log_follow_request(self._project_id, provider, resource, name, since, tail, self.client.timeout)

        with self.client.http_client.stream(**request) as response:
            if response.is_error:
                response.read()
                response.raise_for_status()

            try:
                yield from parse_log_follow_stream(response.iter_lines())
            except httpx.TransportError as error:
                raise LogFollowInterruptedError from error

    def apply_resource[ResourceT: Resource](
        self,
        resource: ResourceT,
        *,
        model: type[ResourceT] | None = None,
        reveal: bool = False,
    ) -> ResourceT | dict[str, Any]:
        """Create or update a resource in this project.

        The resource's ``project_id`` must match the handle's ``project_id``.
        Mismatches raise :class:`ProjectMismatchError` before the HTTP call.

        Args:
            resource: Typed :class:`Resource` to apply.
            model: Resource subclass for typed response; returns raw dict if None.
            reveal: Include secret values in the response.

        Returns:
            Applied resource as typed instance or raw dict.

        Raises:
            ProjectMismatchError: If ``resource.project_id`` does not match
                the scoped project identifier.
            httpx.HTTPStatusError: If the apply operation fails.
        """  # noqa: DOC502
        if resource.project_id != self._project_id:
            raise ProjectMismatchError(self._project_id, resource.project_id)

        params: dict[str, Any] = {}
        if reveal:
            params["reveal"] = "true"

        response = self.client.request(
            "POST",
            build_scoped_path(self._project_id, "apply"),
            json_data=resource.model_dump(),
            params=params,
        )
        if model is not None:
            return model.model_validate(response)
        return response

    def deactivate_resource(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        dry_run: bool = False,
    ) -> TeardownResponse:
        """Deactivate a resource in this project and everything it owns, triggering provider teardown.

        A deactivation of a resource already deactivating retries the
        resources under it whose teardown failed.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            dry_run: Preview the deactivation and its impact without changing
                anything.

        Returns:
            The resource as the deactivation left it, or its untouched state on
            a dry run, with the resources the deactivation reaches.

        Raises:
            httpx.HTTPStatusError: If resource not found or deactivation fails.
        """  # noqa: DOC502
        params = {"provider": provider, "resource": resource, "name": name, "dry_run": dry_run}
        response = self.client.request("POST", build_scoped_path(self._project_id, "deactivate"), params=params)
        return TeardownResponse.model_validate(response)

    def delete_resource(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        dry_run: bool = False,
        force: bool = False,
    ) -> TeardownResponse:
        """Delete a resource in this project and everything it owns, tearing down what is provisioned.

        A delete of a resource already deleting retries the resources under
        it whose teardown failed. ``force`` abandons a resource whose teardown
        failed instead: its row is marked deleted without tearing it down, its
        external object is left running, and it is listed by
        :meth:`list_abandoned_resources`.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            dry_run: Preview the deletion and its impact without changing
                anything.
            force: Abandon the resource instead of tearing it down; allowed
                only on a resource whose teardown failed.

        Returns:
            The resource as the deletion left it, or its untouched state on a
            dry run, with the resources the deletion reaches.

        Raises:
            httpx.HTTPStatusError: If resource not found or deletion fails, or
                with 409 when ``force`` is refused because the resource's
                teardown did not fail or a resource it owns failed to tear
                down.
        """  # noqa: DOC502
        params = {"provider": provider, "resource": resource, "name": name, "dry_run": dry_run, "force": force}
        response = self.client.request("DELETE", build_scoped_path(self._project_id, "by-name"), params=params)
        return TeardownResponse.model_validate(response)

    def list_abandoned_resources(self, *, reveal: bool = False) -> list[dict[str, Any]]:
        """List the resources abandoned in this project, newest first.

        Each abandonment is its own entry, so a resource abandoned, applied
        again and abandoned again appears twice. An entry keeps the config and
        outputs the resource had when it was abandoned, since its external
        object is still running, and names the resource that owned it then.

        Args:
            reveal: Include secret values in the response.

        Returns:
            Abandoned resources as raw dicts.

        Raises:
            httpx.HTTPStatusError: If the project is not found or the request fails.
        """  # noqa: DOC502
        params: dict[str, Any] = {}
        if reveal:
            params["reveal"] = "true"

        return self.client.request("GET", build_scoped_path(self._project_id, "abandoned"), params=params)

    def wait_ready(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        timeout: float | None = 300.0,
        poll_interval: float = 2.0,
    ) -> dict[str, Any]:
        """Poll a project-scoped resource until it reaches READY or FAILED.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            timeout: Maximum seconds to wait before raising :class:`TimeoutError`;
                ``0`` or None waits forever.
            poll_interval: Seconds between polls.

        Returns:
            Final resource payload.

        Raises:
            ResourceFailedError: If the resource transitions to FAILED.
            TimeoutError: If the resource does not reach READY within ``timeout``.
        """  # noqa: DOC502
        deadline = compute_deadline(timeout, time.monotonic())
        resource_id = build_resource_id(self._project_id, provider, resource, name)

        while True:
            payload = self.get_resource(provider, resource, name)

            finished = decide_resource_wait(
                resource_id, payload, LifecycleState.READY, timeout=timeout, deadline=deadline, now=time.monotonic()
            )

            if finished:
                return payload

            time.sleep(poll_interval)

    def wait_deactivated(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        timeout: float | None = 300.0,
        poll_interval: float = 2.0,
    ) -> dict[str, Any]:
        """Poll a project-scoped resource until it reaches DRAFT or FAILED.

        A resource that reaches DELETED, or stops resolving after a
        successful poll, raises :class:`ResourceDeletedError`.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            timeout: Maximum seconds to wait before raising :class:`TimeoutError`;
                ``0`` or None waits forever.
            poll_interval: Seconds between polls.

        Returns:
            Final resource payload.

        Raises:
            ResourceFailedError: If the resource transitions to FAILED.
            ResourceDeletedError: If the resource is deleted before it reaches
                DRAFT.
            TimeoutError: If the resource does not reach DRAFT within ``timeout``.
            httpx.HTTPStatusError: If the first poll reports the resource as
                unknown, or if any poll fails for another reason.
        """  # noqa: DOC502
        deadline = compute_deadline(timeout, time.monotonic())
        resource_id = build_resource_id(self._project_id, provider, resource, name)
        observed = False

        while True:
            try:
                payload = self.get_resource(provider, resource, name)
            except httpx.HTTPStatusError as error:
                if is_resource_archived(error.response.status_code, observed):
                    raise ResourceDeletedError(resource_id=resource_id) from error
                raise

            observed = True

            finished = decide_deactivation_wait(
                resource_id, payload, timeout=timeout, deadline=deadline, now=time.monotonic()
            )

            if finished:
                return payload

            time.sleep(poll_interval)

    def wait_deleted(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        timeout: float | None = 300.0,
        poll_interval: float = 2.0,
    ) -> None:
        """Poll a project-scoped resource until it reaches DELETED.

        Deletion is a lifecycle phase: the row survives its own teardown in the
        DELETED state for a retention window, then is archived and stops
        resolving. A 404 therefore carries three meanings — never existed,
        archived before this wait started, archived mid-wait — which the wait
        collapses into two outcomes: a 404 raised before any successful poll is
        a lookup failure and propagates, while a 404 after the resource has been
        observed at least once means the archive won the race against the poll
        and counts as success.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            timeout: Maximum seconds to wait before raising :class:`TimeoutError`;
                ``0`` or None waits forever.
            poll_interval: Seconds between polls.

        Raises:
            ResourceFailedError: If the resource transitions to FAILED.
            TimeoutError: If the resource does not reach DELETED within ``timeout``.
            httpx.HTTPStatusError: If the first poll reports the resource as
                unknown, or if any poll fails for another reason.
        """  # noqa: DOC502
        deadline = compute_deadline(timeout, time.monotonic())
        resource_id = build_resource_id(self._project_id, provider, resource, name)
        observed = False

        while True:
            try:
                payload = self.get_resource(provider, resource, name)
            except httpx.HTTPStatusError as error:
                if is_resource_archived(error.response.status_code, observed):
                    return
                raise

            observed = True

            finished = decide_resource_wait(
                resource_id, payload, LifecycleState.DELETED, timeout=timeout, deadline=deadline, now=time.monotonic()
            )

            if finished:
                return

            time.sleep(poll_interval)


class AsyncProjectResources:
    """Project-scoped async resource operations for :class:`AsyncPragmaClient`.

    Mirror of :class:`ProjectResources` for the async client.
    """

    def __init__(self, client: AsyncPragmaClient, project_id: str) -> None:
        """Scope the parent async client to a specific project.

        Args:
            client: Parent asynchronous client.
            project_id: Project identifier to scope operations to.

        Raises:
            InvalidResourceIdentityError: If ``project_id`` is empty, contains
                the reserved ``::`` separator, or has control characters.
        """  # noqa: DOC502
        validate_segment(project_id, "project_id")
        self.client = client
        self._project_id = project_id

    @property
    def project_id(self) -> str:
        """Project identifier this handle is scoped to."""
        return self._project_id

    async def declare_file_upload(self, name: str, declaration: FileUploadDeclaration) -> DeclaredFileUpload:
        """Async mirror of :meth:`ProjectResources.declare_file_upload`.

        Args:
            name: Name of the file in this project.
            declaration: Size, content type and base64 MD5 of the file.

        Returns:
            The upload operation, with the address while there are bytes to send.

        Raises:
            httpx.HTTPStatusError: As :meth:`ProjectResources.declare_file_upload` describes.
            pydantic.ValidationError: If the answer's upload address is not
                an ``http`` or ``https`` URL with a host, or carries a header
                httpx cannot send.
        """  # noqa: DOC502
        response = await self.client.request(
            "POST",
            build_file_upload_path(self._project_id, name),
            json_data=declaration.model_dump(mode="json"),
        )
        return DeclaredFileUpload.model_validate(response)

    async def get_file_upload(self, name: str) -> FileUploadProgress:
        """Async mirror of :meth:`ProjectResources.get_file_upload`.

        Args:
            name: Name of the file in this project.

        Returns:
            The upload's operation and outcome; the file's metadata once ``stored``.

        Raises:
            httpx.HTTPStatusError: 404 when no upload of the file is
                recorded, or any other failed request.
        """  # noqa: DOC502
        response = await self.client.request("GET", build_file_upload_path(self._project_id, name))
        return FileUploadProgress.model_validate(response)

    async def upload_file(self, name: str, source: bytes | Path | BinaryIO, content_type: str) -> FileMetadata:
        """Async mirror of :meth:`ProjectResources.upload_file`, the file opened, hashed and read off the event loop.

        When the call returns, the file exists and a ``pragma://files/<name>``
        reference applied next, from a resource of this project, resolves to it.

        Args:
            name: Name of the file in this project.
            source: The content: bytes held in memory, the path of a regular
                file, or a regular file opened for binary reading, read from
                its start and left open.
            content_type: Media type the file is stored and served with, such
                as ``application/pdf``.

        Returns:
            The stored file's metadata.

        Raises:
            TypeError: If the file is opened in text mode.
            ValueError: If the file is not a regular file.
            OSError: If the file cannot be opened or read.
            FileUploadNotStoredError: As :meth:`ProjectResources.upload_file` describes.
            FileUploadPendingError: As :meth:`ProjectResources.upload_file` describes.
            UploadError: If storage refuses the upload otherwise.
            httpx.HTTPStatusError: As :meth:`declare_file_upload` and
                :meth:`get_file_upload` describe.
            pydantic.ValidationError: As :meth:`declare_file_upload` describes.
            httpx.TransportError: If the upload cannot reach storage or a
                connect, write or read takes longer than
                :data:`~pragma_sdk.storage_upload.UPLOAD_TIMEOUT_SECONDS`.
        """  # noqa: DOC502
        async with open_upload_source_async(source) as upload_source:
            with reporting_changed_source(name, None):
                md5 = await run_in_worker_thread(read_content_md5, upload_source.file, upload_source.size)

            declaration = FileUploadDeclaration(size=upload_source.size, content_type=content_type, md5=md5)
            declared = await declare_file_upload_when_free_async(
                lambda: self.declare_file_upload(name, declaration), name
            )

            if declared.upload is not None:
                await send_file_upload_async(
                    self.client.upload_transport, declared.upload, upload_source, name, declared.operation_id
                )

        return await wait_file_stored_async(lambda: self.get_file_upload(name), name, declared.operation_id)

    async def list_resources[ResourceT: Resource](
        self,
        provider: str | None = None,
        resource: str | None = None,
        tags: list[str] | None = None,
        health: HealthStatus | None = None,
        *,
        model: type[ResourceT] | None = None,
        reveal: bool = False,
    ) -> list[ResourceT] | list[dict[str, Any]]:
        """List resources in this project with optional filters.

        Args:
            provider: Filter by provider name.
            resource: Filter by resource type.
            tags: Filter by tags (must match all).
            health: Filter by projected health.
            model: Resource subclass for typed response; returns raw dicts if None.
            reveal: Include secret values in the response.

        Returns:
            List of resources as typed instances or raw dicts.

        Raises:
            httpx.HTTPStatusError: If the request fails.
        """  # noqa: DOC502
        params: dict[str, Any] = {}
        if provider:
            params["provider"] = provider
        if resource:
            params["resource"] = resource
        if tags:
            params["tags"] = tags
        if health is not None:
            params["health"] = health.value
        if reveal:
            params["reveal"] = "true"

        response = await self.client.request("GET", build_scoped_path(self._project_id), params=params)
        if model is not None:
            return [model.model_validate(item) for item in response]
        return response

    async def get_resource[ResourceT: Resource](
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        model: type[ResourceT] | None = None,
        reveal: bool = False,
    ) -> ResourceT | dict[str, Any]:
        """Fetch a single resource by coordinates within this project.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            model: Resource subclass for typed response; returns raw dict if None.
            reveal: Include secret values in the response.

        Returns:
            Resource as typed instance or raw dict.

        Raises:
            httpx.HTTPStatusError: If resource not found or request fails.
        """  # noqa: DOC502
        params: dict[str, Any] = {"provider": provider, "resource": resource, "name": name}
        if reveal:
            params["reveal"] = "true"

        response = await self.client.request("GET", build_scoped_path(self._project_id, "by-name"), params=params)
        if model is not None:
            return model.model_validate(response)
        return response

    async def list_resource_history(self, provider: str, resource: str, name: str) -> list[ResourceHistoryEvent]:
        """List the history of a resource in this project, newest first.

        The history keeps 30 days of transitions, outlives a delete, and shows
        every lifetime of a resource deleted and recreated under the same ID.
        An ID with no history, one that never existed included, returns an
        empty list.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.

        Returns:
            Recorded transitions, newest first.

        Raises:
            httpx.HTTPStatusError: If the project is not found or the request fails.
        """  # noqa: DOC502
        params = {"provider": provider, "resource": resource, "name": name}
        response = await self.client.request("GET", build_scoped_path(self._project_id, "history"), params=params)
        return [ResourceHistoryEvent.model_validate(item) for item in response]

    async def get_resource_vitals(self, provider: str, resource: str, name: str) -> Vitals:
        """Fetch the vitals a resource's provider reports for it in this project.

        The provider reads them live from the object on each call, so the
        answer reflects the object at the moment of the call.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.

        Returns:
            Vitals the provider reported for the resource.

        Raises:
            httpx.HTTPStatusError: If the resource is not found or not applied yet,
                the provider cannot report its vitals, or the request fails.
        """  # noqa: DOC502
        params = {"provider": provider, "resource": resource, "name": name}
        response = await self.client.request("GET", build_scoped_path(self._project_id, "vitals"), params=params)
        return Vitals.model_validate(response)

    async def logs(
        self, provider: str, resource: str, name: str, *, since: datetime | None = None, tail: int = 100
    ) -> list[LogEntry]:
        """Fetch a resource's recent log entries from its provider.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            since: Only include entries at or after this timezone-aware timestamp.
            tail: Maximum number of recent entries.

        Returns:
            The log entries the provider reported.

        Raises:
            ValueError: If ``since`` has no timezone.
            httpx.HTTPStatusError: If the resource is not found or not applied yet,
                the provider cannot report its logs, or the request fails.
        """  # noqa: DOC502
        params = build_log_query(provider, resource, name, since, tail)
        response = await self.client.request("GET", build_scoped_path(self._project_id, "logs"), params=params)
        return [LogEntry.model_validate(item) for item in response]

    async def follow_logs(
        self, provider: str, resource: str, name: str, *, since: datetime | None = None, tail: int = 100
    ) -> AsyncGenerator[LogFollowEvent]:
        """Stream a resource's log entries as its provider writes them.

        The ``tail`` most recent entries come first, then each new one.
        Delivery is at most once, with no replay. The stream ends with one
        ``end`` or ``error`` event. To stop early, iterate inside
        ``contextlib.aclosing``; breaking out of ``async for`` alone leaves
        the connection open until the event loop finalizes the generator.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            since: Only include entries at or after this timezone-aware timestamp.
            tail: Maximum number of recent entries.

        Yields:
            ``entry`` events, then one ``end`` or ``error`` event.

        Raises:
            ValueError: If ``since`` has no timezone.
            httpx.HTTPStatusError: If the API refuses the stream, such as 501
                for a resource type that cannot follow its logs; its response
                body is read, so it carries the API's message.
            httpx.TransportError: If the connection cannot be opened.
            ValidationError: If an event's data is not JSON matching its shape.
            LogFollowInterruptedError: If the connection breaks, goes silent
                past the API's keep-alive interval, or closes without a terminal event.
        """  # noqa: DOC502
        request = build_log_follow_request(self._project_id, provider, resource, name, since, tail, self.client.timeout)

        async with self.client.http_client.stream(**request) as response:
            if response.is_error:
                await response.aread()
                response.raise_for_status()

            try:
                async for event in parse_log_follow_stream_async(response.aiter_lines()):
                    yield event
            except httpx.TransportError as error:
                raise LogFollowInterruptedError from error

    async def apply_resource[ResourceT: Resource](
        self,
        resource: ResourceT,
        *,
        model: type[ResourceT] | None = None,
        reveal: bool = False,
    ) -> ResourceT | dict[str, Any]:
        """Create or update a resource in this project.

        Args:
            resource: Typed :class:`Resource` to apply.
            model: Resource subclass for typed response; returns raw dict if None.
            reveal: Include secret values in the response.

        Returns:
            Applied resource as typed instance or raw dict.

        Raises:
            ProjectMismatchError: If ``resource.project_id`` does not match
                the scoped project identifier.
            httpx.HTTPStatusError: If the apply operation fails.
        """  # noqa: DOC502
        if resource.project_id != self._project_id:
            raise ProjectMismatchError(self._project_id, resource.project_id)

        params: dict[str, Any] = {}
        if reveal:
            params["reveal"] = "true"

        response = await self.client.request(
            "POST",
            build_scoped_path(self._project_id, "apply"),
            json_data=resource.model_dump(),
            params=params,
        )
        if model is not None:
            return model.model_validate(response)
        return response

    async def deactivate_resource(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        dry_run: bool = False,
    ) -> TeardownResponse:
        """Deactivate a resource in this project and everything it owns, triggering provider teardown.

        A deactivation of a resource already deactivating retries the
        resources under it whose teardown failed.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            dry_run: Preview the deactivation and its impact without changing
                anything.

        Returns:
            The resource as the deactivation left it, or its untouched state on
            a dry run, with the resources the deactivation reaches.

        Raises:
            httpx.HTTPStatusError: If resource not found or deactivation fails.
        """  # noqa: DOC502
        params = {"provider": provider, "resource": resource, "name": name, "dry_run": dry_run}
        response = await self.client.request("POST", build_scoped_path(self._project_id, "deactivate"), params=params)
        return TeardownResponse.model_validate(response)

    async def delete_resource(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        dry_run: bool = False,
        force: bool = False,
    ) -> TeardownResponse:
        """Delete a resource in this project and everything it owns, tearing down what is provisioned.

        A delete of a resource already deleting retries the resources under
        it whose teardown failed. ``force`` abandons a resource whose teardown
        failed instead: its row is marked deleted without tearing it down, its
        external object is left running, and it is listed by
        :meth:`list_abandoned_resources`.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            dry_run: Preview the deletion and its impact without changing
                anything.
            force: Abandon the resource instead of tearing it down; allowed
                only on a resource whose teardown failed.

        Returns:
            The resource as the deletion left it, or its untouched state on a
            dry run, with the resources the deletion reaches.

        Raises:
            httpx.HTTPStatusError: If resource not found or deletion fails, or
                with 409 when ``force`` is refused because the resource's
                teardown did not fail or a resource it owns failed to tear
                down.
        """  # noqa: DOC502
        params = {"provider": provider, "resource": resource, "name": name, "dry_run": dry_run, "force": force}
        response = await self.client.request("DELETE", build_scoped_path(self._project_id, "by-name"), params=params)
        return TeardownResponse.model_validate(response)

    async def list_abandoned_resources(self, *, reveal: bool = False) -> list[dict[str, Any]]:
        """List the resources abandoned in this project, newest first.

        Each abandonment is its own entry, so a resource abandoned, applied
        again and abandoned again appears twice. An entry keeps the config and
        outputs the resource had when it was abandoned, since its external
        object is still running, and names the resource that owned it then.

        Args:
            reveal: Include secret values in the response.

        Returns:
            Abandoned resources as raw dicts.

        Raises:
            httpx.HTTPStatusError: If the project is not found or the request fails.
        """  # noqa: DOC502
        params: dict[str, Any] = {}
        if reveal:
            params["reveal"] = "true"

        return await self.client.request("GET", build_scoped_path(self._project_id, "abandoned"), params=params)

    async def wait_ready(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        timeout: float | None = 300.0,
        poll_interval: float = 2.0,
    ) -> dict[str, Any]:
        """Poll a project-scoped resource until it reaches READY or FAILED.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            timeout: Maximum seconds to wait before raising :class:`TimeoutError`;
                ``0`` or None waits forever.
            poll_interval: Seconds between polls.

        Returns:
            Final resource payload.

        Raises:
            ResourceFailedError: If the resource transitions to FAILED.
            TimeoutError: If the resource does not reach READY within ``timeout``.
        """  # noqa: DOC502
        loop = asyncio.get_running_loop()
        deadline = compute_deadline(timeout, loop.time())
        resource_id = build_resource_id(self._project_id, provider, resource, name)

        while True:
            payload = await self.get_resource(provider, resource, name)

            finished = decide_resource_wait(
                resource_id, payload, LifecycleState.READY, timeout=timeout, deadline=deadline, now=loop.time()
            )

            if finished:
                return payload

            await asyncio.sleep(poll_interval)

    async def wait_deactivated(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        timeout: float | None = 300.0,
        poll_interval: float = 2.0,
    ) -> dict[str, Any]:
        """Poll a project-scoped resource until it reaches DRAFT or FAILED.

        A resource that reaches DELETED, or stops resolving after a
        successful poll, raises :class:`ResourceDeletedError`.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            timeout: Maximum seconds to wait before raising :class:`TimeoutError`;
                ``0`` or None waits forever.
            poll_interval: Seconds between polls.

        Returns:
            Final resource payload.

        Raises:
            ResourceFailedError: If the resource transitions to FAILED.
            ResourceDeletedError: If the resource is deleted before it reaches
                DRAFT.
            TimeoutError: If the resource does not reach DRAFT within ``timeout``.
            httpx.HTTPStatusError: If the first poll reports the resource as
                unknown, or if any poll fails for another reason.
        """  # noqa: DOC502
        loop = asyncio.get_running_loop()
        deadline = compute_deadline(timeout, loop.time())
        resource_id = build_resource_id(self._project_id, provider, resource, name)
        observed = False

        while True:
            try:
                payload = await self.get_resource(provider, resource, name)
            except httpx.HTTPStatusError as error:
                if is_resource_archived(error.response.status_code, observed):
                    raise ResourceDeletedError(resource_id=resource_id) from error
                raise

            observed = True

            finished = decide_deactivation_wait(
                resource_id, payload, timeout=timeout, deadline=deadline, now=loop.time()
            )

            if finished:
                return payload

            await asyncio.sleep(poll_interval)

    async def wait_deleted(
        self,
        provider: str,
        resource: str,
        name: str,
        *,
        timeout: float | None = 300.0,
        poll_interval: float = 2.0,
    ) -> None:
        """Poll a project-scoped resource until it reaches DELETED.

        Deletion is a lifecycle phase: the row survives its own teardown in the
        DELETED state for a retention window, then is archived and stops
        resolving. A 404 therefore carries three meanings — never existed,
        archived before this wait started, archived mid-wait — which the wait
        collapses into two outcomes: a 404 raised before any successful poll is
        a lookup failure and propagates, while a 404 after the resource has been
        observed at least once means the archive won the race against the poll
        and counts as success.

        Args:
            provider: Provider that manages the resource.
            resource: Resource type name.
            name: Resource instance name.
            timeout: Maximum seconds to wait before raising :class:`TimeoutError`;
                ``0`` or None waits forever.
            poll_interval: Seconds between polls.

        Raises:
            ResourceFailedError: If the resource transitions to FAILED.
            TimeoutError: If the resource does not reach DELETED within ``timeout``.
            httpx.HTTPStatusError: If the first poll reports the resource as
                unknown, or if any poll fails for another reason.
        """  # noqa: DOC502
        loop = asyncio.get_running_loop()
        deadline = compute_deadline(timeout, loop.time())
        resource_id = build_resource_id(self._project_id, provider, resource, name)
        observed = False

        while True:
            try:
                payload = await self.get_resource(provider, resource, name)
            except httpx.HTTPStatusError as error:
                if is_resource_archived(error.response.status_code, observed):
                    return
                raise

            observed = True

            finished = decide_resource_wait(
                resource_id, payload, LifecycleState.DELETED, timeout=timeout, deadline=deadline, now=loop.time()
            )

            if finished:
                return

            await asyncio.sleep(poll_interval)
