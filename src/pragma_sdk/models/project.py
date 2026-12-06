"""Project model — the unit of scoping for resources.

A :class:`Project` groups resources for a single organization. Every
resource on the platform belongs to exactly one project; the project is
the scope for listing, applying, and deleting resources.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from pragma_sdk.models.api import Blocker, TeardownImpact
from pragma_sdk.models.enums import ProjectLifecycleState


class Project(BaseModel):
    """A project owned by an organization.

    Attributes:
        project_id: Unique project identifier (server-assigned UUID).
        organization_id: Organization the project belongs to.
        name: Human-readable project name.
        lifecycle_state: Whether the project is ``active`` or ``deleting``.
        created_at: Timestamp when the project was created.
        updated_at: Timestamp of the last update.
    """

    model_config = ConfigDict(frozen=True)

    project_id: str
    organization_id: str
    name: str
    lifecycle_state: ProjectLifecycleState
    created_at: datetime
    updated_at: datetime


class ProjectDetail(Project):
    """A single project as a read returns it, with what its deletion waits for.

    Attributes:
        blockers: Resources the deletion waits for, with why and the command
            that clears each; empty unless the project is ``deleting``.
    """

    blockers: list[Blocker] = Field(default_factory=list)


class ProjectDeletionResponse(Project):
    """A project a delete was requested on, with every resource the deletion reaches.

    Attributes:
        impact: Resources the deletion reaches and what happens to each; a
            dry run computes the same list and writes nothing. Empty for a
            project already ``deleting``, which the request leaves as it
            stands.
        dry_run: Whether the call only previewed the deletion.
    """

    impact: list[TeardownImpact]
    dry_run: bool


class CreateProjectRequest(BaseModel):
    """Request body for creating a new project.

    Attributes:
        name: Human-readable project name. The server assigns the
            project's ID.
    """

    name: str


class UpdateProjectRequest(BaseModel):
    """Request body for updating project metadata.

    Only ``name`` may be updated.

    Attributes:
        name: New human-readable name for the project.
    """

    name: str


class DeleteProjectRequest(BaseModel):
    """Typed-confirmation request for deleting a project.

    Deleting a project deletes every resource in it, tearing down what is
    provisioned, and cannot be undone. The server rejects a delete whose
    ``confirmation`` is not the project's current ``name``. A dry run sends
    no request body, so it needs no confirmation.

    Attributes:
        confirmation: Must equal the target project's name.
    """

    confirmation: str
