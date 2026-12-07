"""API response models for provider, organization, API key and user operations."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, SecretStr, model_validator
from pydantic import Field as PydanticField

from pragma_sdk.models.enums import (
    MemberRole,
    OrganizationStatus,
    ProviderFailureCode,
    ResponseStatus,
    TeardownAction,
)
from pragma_sdk.protocol.frames import CHILDREN_PENDING_WITH_OUTPUTS_MESSAGE
from pragma_sdk.types import EventType, LifecycleState


class ProviderResponse(BaseModel):
    """Provider response reporting the outcome of a lifecycle event.

    Attributes:
        event_id: Id of the lifecycle event answered.
        event_type: Lifecycle event answered.
        resource_id: Canonical id of the resource the event acts on.
        organization_id: Organization owning the resource.
        provider_version: Version of the provider that ran the operation and
            built the reply; the platform records it with the outputs of a
            success.
        status: Whether the event succeeded.
        outputs: Outputs of a successful create or update, or ``None``.
        children_pending: Whether a successful create or update waits for
            the resources its operation applied to be ready; such a response
            carries no outputs.
        error: Why the event failed, or ``None``.
        failure_code: Kind of a failure whose reason the platform words
            itself, or ``None`` for any other failure and for a success.
        timestamp: When the response was built.
    """

    event_id: str
    event_type: EventType
    resource_id: str
    organization_id: str
    provider_version: str = PydanticField(min_length=1)
    status: ResponseStatus
    outputs: dict | None = None
    children_pending: bool = False
    error: str | None = None
    failure_code: ProviderFailureCode | None = None
    timestamp: datetime

    @model_validator(mode="after")
    def refuse_misplaced_children_pending(self) -> Self:
        """Refuse ``children_pending`` on a failure or together with outputs.

        Returns:
            The validated response.

        Raises:
            ValueError: If ``children_pending`` is set on a response whose
                status is not ``SUCCESS``, or whose outputs are not ``None``.
        """
        if not self.children_pending:
            return self

        if self.status != ResponseStatus.SUCCESS:
            raise ValueError("Only a successful response can wait for its children.")

        if self.outputs is not None:
            raise ValueError(CHILDREN_PENDING_WITH_OUTPUTS_MESSAGE)

        return self


class ResourceSchema(BaseModel):
    """Metadata about a registered resource type.

    Attributes:
        serving: Whether Pragmatiks would accept an apply of this type now.
            False while its provider has never served a version, after its
            installation failed, while it is being uninstalled, or while it
            moves its resources to a new version.
    """

    provider: str
    resource: str
    config_schema: dict[str, Any] | None = None
    outputs_schema: dict[str, Any] = PydanticField(default_factory=dict)
    description: str | None = None
    serving: bool
    tags: list[str] | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class TeardownImpact(BaseModel):
    """One resource a teardown reaches, and what happens to it.

    Attributes:
        id: Resource identity in ``provider/resource/name`` form.
        name: Resource instance name.
        provider: Provider that manages the resource.
        resource: Resource type name.
        lifecycle_state: State the resource is in before the teardown runs.
        action: What the teardown does to the resource.
    """

    id: str
    name: str
    provider: str
    resource: str
    lifecycle_state: LifecycleState
    action: TeardownAction


class TeardownResponse(BaseModel):
    """A deactivated or deleted resource, with everything the teardown reaches.

    Mirrors the API response: the target resource's own fields sit alongside
    the impact list. Resource fields other than ``lifecycle_state`` are kept as
    model extras and reachable through ``model_extra``.

    Attributes:
        lifecycle_state: State the target resource is in after the call, or its
            untouched state for a dry run.
        impact: Resources the teardown reaches, the requested one first. On a
            real call the walk and its write are one transaction, so this is
            what the request recorded; a dry run computes the same walk and
            writes nothing.
        dry_run: Whether the call only previewed the teardown.
    """

    model_config = ConfigDict(extra="allow")

    lifecycle_state: LifecycleState
    impact: list[TeardownImpact]
    dry_run: bool


class Blocker(BaseModel):
    """A resource that a resource or an uninstall waits for, with the command that clears it.

    A resource waits for a dependency or a resource it owns; a ``deleting``
    installation's uninstall waits for each root of its provider that is not
    deleted yet.

    Attributes:
        project: Project the resource it waits for belongs to.
        resource: Identity of the resource it waits for, in
            ``provider/resource/name`` form.
        reason: Why it waits for that resource.
        command: Command that shows the resource it waits for, or, for a
            failed child a teardown waits for or a root an uninstall waits
            for, tears it down.
        force_command: Command that abandons a resource whose teardown
            failed, deleting it and leaving its external object running;
            ``None`` on every other blocker.
        blocked_message: Why the waiting resource cannot finish, naming both
            commands; set only with ``force_command``, and never on a root an
            uninstall waits for.
    """

    project: str
    resource: str
    reason: str
    command: str
    force_command: str | None = None
    blocked_message: str | None = None


class LifecycleEventFrame(BaseModel):
    """One frame from the API's lifecycle event stream.

    The API streams the full resource record after each state transition with
    the transition metadata folded in. Resource fields the SDK does not declare
    are kept as model extras and reachable through ``model_extra``.

    Attributes:
        id: Resource identity in ``provider/resource/name`` form.
        project_id: Project that owns the resource.
        provider: Provider that manages the resource.
        resource: Resource type name.
        name: Resource instance name.
        lifecycle_state: State the resource is in after the transition.
        from_state: State before the transition, absent when the API pushed the
            record without transition metadata.
        event_type: Lifecycle event that caused the transition.
        action: Action the API attached to the notification.
        error: Error message when the resource is FAILED.
    """

    model_config = ConfigDict(extra="allow")

    id: str
    project_id: str
    provider: str
    resource: str
    name: str
    lifecycle_state: LifecycleState
    from_state: LifecycleState | None = None
    event_type: str | None = None
    action: str | None = None
    error: str | None = None


class ResourceHistoryEvent(BaseModel):
    """One recorded lifecycle transition in a resource's history.

    History is kept for 30 days, also after the resource is deleted, and
    includes earlier lifetimes of a resource deleted and recreated under the
    same ID.

    Attributes:
        from_state: State before the transition, absent for a resource's first event.
        to_state: State the resource entered.
        event_type: Lifecycle event recorded for the transition.
        provider_version: Version of the provider that ran the operation this
            transition settles; None when the transition settles no operation
            or the operation ran past its deadline.
        error: Failure message, when the transition recorded one.
        timestamp: When the transition happened.
    """

    from_state: LifecycleState | None = None
    to_state: LifecycleState
    event_type: str
    provider_version: str | None = None
    error: str | None = None
    timestamp: datetime


class Organization(BaseModel):
    """Organization details.

    Attributes:
        organization_id: Unique identifier for the organization.
        name: Display name of the organization.
        slug: URL-friendly identifier for the organization.
        status: Lifecycle status of the organization.
        created_at: When the organization was created.
        updated_at: When the organization was last updated.
    """

    organization_id: str
    name: str
    slug: str
    status: OrganizationStatus
    created_at: datetime
    updated_at: datetime


class OrganizationStatusResponse(BaseModel):
    """Stored status of the caller's organization, with its slug and bootstrap error.

    Attributes:
        status: Lifecycle status of the organization; ``BOOTSTRAPPING``
            while no organization record exists yet.
        slug: URL-friendly identifier for the organization, or None while
            no organization record exists yet.
        bootstrap_error: Why setting up the organization failed, set only
            when status is ``BOOTSTRAP_FAILED``; None in every other status.
        blockers: Resources the organization's deletion waits for, each
            with the command that retries its teardown and the command that
            abandons it; empty unless status is ``DELETING``, and empty
            while deletion waits only on platform teardown.
    """

    status: OrganizationStatus
    slug: str | None = None
    bootstrap_error: str | None = None
    blockers: list[Blocker] = PydanticField(default_factory=list)


class OrganizationMember(BaseModel):
    """One member of the caller's organization.

    Attributes:
        user_id: Pragmatiks user ID of the member.
        identifier: Email address or username the member signs in to
            Pragmatiks with, or None when none is shared.
        role: Role the member holds in the organization.
    """

    user_id: str
    identifier: str | None = None
    role: MemberRole


class ApiKey(BaseModel):
    """An API key of the caller's organization, without its secret.

    Attributes:
        id: Unique key identifier.
        name: Human-readable label supplied at creation.
        created_at: When the key was created.
        last_used_at: When the key last authenticated a request, or None
            when it has never been used.
    """

    id: str
    name: str
    created_at: datetime
    last_used_at: datetime | None = None


class CreatedApiKey(BaseModel):
    """A freshly created API key, including its one-time secret.

    Attributes:
        id: Unique key identifier.
        name: Human-readable label supplied at creation.
        secret: The key secret, returned only by the creation call and
            never retrievable afterwards. Masked in repr and logs; read it
            with ``get_secret_value()``.
        created_at: When the key was created.
    """

    model_config = ConfigDict(hide_input_in_errors=True)

    id: str
    name: str
    secret: SecretStr
    created_at: datetime


class UserInfo(BaseModel):
    """Current user information from authentication.

    Attributes:
        user_id: Unique identifier from Clerk authentication.
        email: User's primary email address (None if not set).
        organization_id: Clerk organization identifier.
        organization_name: Name of the user's organization (None if not available).
    """

    user_id: str
    email: str | None = None
    organization_id: str
    organization_name: str | None = None
