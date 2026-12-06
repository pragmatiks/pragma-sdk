"""Enumeration types for the Pragma SDK."""

from __future__ import annotations

from enum import StrEnum

from pragma_sdk.types import EventType as EventType


class ResponseStatus(StrEnum):
    """Provider response status: SUCCESS or FAILURE."""

    SUCCESS = "success"
    FAILURE = "failure"


class ProviderFailureCode(StrEnum):
    """Kind of a failed provider response whose reason the platform words itself.

    ``ALREADY_EXISTS``: the object at the resource's identity is not one this
    resource created, so Pragmatiks refused to write it. ``CONFORMANCE``:
    once the lifecycle method returned, observing the object disagreed with
    it: the outputs differ from what observing returns, or the object is
    still present after its deletion.
    """

    ALREADY_EXISTS = "already_exists"
    CONFORMANCE = "conformance"


class VersionStatus(StrEnum):
    """Where a provider version is between its declaration and admission.

    Declaring a version leaves it ``AWAITING_WHEEL`` until its wheel is
    uploaded. Once the wheel is in storage the platform records it
    (``STAGED``) and queues it for the organization's provider host
    (``QUEUED``); the host takes it (``ADMITTING``) and, once admitted, the
    platform publishes it (``PROMOTING``). Admission ends the version
    ``PUBLISHED``, which makes it installable, or ``FAILED``, after which the
    version can be published again. Every other status means admission is
    still in flight.
    """

    AWAITING_WHEEL = "awaiting_wheel"
    STAGED = "staged"
    QUEUED = "queued"
    ADMITTING = "admitting"
    PROMOTING = "promoting"
    PUBLISHED = "published"
    FAILED = "failed"


SETTLED_VERSION_STATUSES = frozenset({VersionStatus.PUBLISHED, VersionStatus.FAILED})
"""Statuses that end an admission attempt.

``PUBLISHED`` is final; ``FAILED`` lasts until the version is published again.
"""


class AdmissionFailureCategory(StrEnum):
    """Why a provider version failed admission."""

    WHEEL_REFUSED = "wheel_refused"
    WHEEL_TOO_LARGE = "wheel_too_large"
    WHEEL_LOST = "wheel_lost"
    DIGEST_MISMATCH = "digest_mismatch"
    PYTHON_UNAVAILABLE = "python_unavailable"
    DEPENDENCY_RESOLUTION_FAILED = "dependency_resolution_failed"
    DEPENDENCY_BUILD_FAILED = "dependency_build_failed"
    UNDECLARED_EMBEDDED_PROVIDER = "undeclared_embedded_provider"
    UNREGISTERED_EMBEDDED_PROVIDER = "unregistered_embedded_provider"
    EMBEDDED_PROVIDER_NOT_DEPENDED_ON = "embedded_provider_not_depended_on"
    UNSUPPORTED_PROTOCOL = "unsupported_protocol"
    PROTOCOL_NEWER_THAN_HOST = "protocol_newer_than_host"
    IMPORT_FAILED = "import_failed"
    MEMORY_EXCEEDED = "memory_exceeded"
    MISSING_OBSERVE = "missing_observe"
    MISSING_OUTPUTS = "missing_outputs"
    OPERATION_DEADLINE_OUT_OF_RANGE = "operation_deadline_out_of_range"
    STORED_WHEEL_CONFLICT = "stored_wheel_conflict"
    DEADLINE_EXCEEDED = "deadline_exceeded"
    PLATFORM_ERROR = "platform_error"
    ORGANIZATION_DELETED = "organization_deleted"


class TeardownAction(StrEnum):
    """What a teardown does to one resource its cascade reaches.

    ``TEARDOWN`` tears the resource down; ``WALK_THROUGH`` leaves it as it is
    and carries on into what it owns; ``DEPENDENT_WAITING`` sets it to
    waiting until the resource it reads from is available again;
    ``DEPENDENT_FAILED`` fails it because the resource it reads from is
    deleted; ``ABANDON`` marks a resource whose teardown failed deleted
    without tearing it down, leaving its external object running.
    """

    TEARDOWN = "teardown"
    WALK_THROUGH = "walk_through"
    DEPENDENT_WAITING = "dependent_waiting"
    DEPENDENT_FAILED = "dependent_failed"
    ABANDON = "abandon"


class InstallationLifecycleState(StrEnum):
    """Where a provider installation is.

    An operation is requested (``PENDING``), the provider host starts its
    version (``PROCESSING``) and the installation ends ``READY`` or
    ``FAILED``; ``DELETING`` lasts until an uninstall removes it. A version
    change whose target has started beside the serving version waits in
    ``DRAINING`` for the running resource operations to end, then
    ``TRANSLATING`` while the stored resources move to the target's shape
    one published version at a time, then ``SWAPPING`` while the host
    switches to the target.
    """

    PENDING = "pending"
    PROCESSING = "processing"
    DRAINING = "draining"
    TRANSLATING = "translating"
    SWAPPING = "swapping"
    READY = "ready"
    FAILED = "failed"
    DELETING = "deleting"


class InstallationOperationType(StrEnum):
    """Kind of operation a provider installation runs or last ran.

    ``INSTALL`` installs it, or installs a failed one again; ``UPGRADE`` and
    ``DOWNGRADE`` move it to a newer or an older version; ``START`` starts a
    ready installation on a new provider host; ``UNINSTALL`` removes it.
    """

    INSTALL = "install"
    UPGRADE = "upgrade"
    DOWNGRADE = "downgrade"
    START = "start"
    UNINSTALL = "uninstall"


class ProjectLifecycleState(StrEnum):
    """Where a project is.

    A project is ``ACTIVE`` until it is deleted; ``DELETING`` lasts while its
    resources are deleted, and the project is removed once every one is.
    """

    ACTIVE = "active"
    DELETING = "deleting"


class ProviderScope(StrEnum):
    """Scope of a provider in the catalog."""

    PUBLIC = "public"
    TENANT = "tenant"


class MemberRole(StrEnum):
    """Role a member holds in a Pragmatiks organization.

    An admin manages the organization: its members, its API keys and its
    deletion. A member uses the organization's projects and resources.
    """

    ADMIN = "admin"
    MEMBER = "member"


class OrganizationStatus(StrEnum):
    """Lifecycle status of an organization.

    Mirrors the API's organization lifecycle: an organization is created in
    ``BOOTSTRAPPING`` while the bootstrap worker provisions its tenant
    namespace, reaches ``READY`` once usable, or lands in ``BOOTSTRAP_FAILED``
    if the bootstrap deadline passes before setup finishes. ``DEACTIVATING``
    and ``DELETED`` cover teardown.
    """

    BOOTSTRAPPING = "bootstrapping"
    READY = "ready"
    BOOTSTRAP_FAILED = "bootstrap_failed"
    DEACTIVATING = "deactivating"
    DELETED = "deleted"


class OrganizationBootstrapState(StrEnum):
    """Public bootstrap state of the caller's organization.

    The API collapses the organization lifecycle into three states:
    ``BOOTSTRAPPING`` while setup runs (keep polling), ``READY`` once the
    organization is usable, and ``FAILED`` for a terminal state that does
    not recover on its own.
    """

    BOOTSTRAPPING = "bootstrapping"
    READY = "ready"
    FAILED = "failed"
