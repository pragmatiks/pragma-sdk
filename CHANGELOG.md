## v38.1.4 (2026-12-10)

### Refactor

- **config**: flatten the credentials entry match (PRA-987)
- **config**: extract the credentials and current context parsers from the file readers (PRA-987)

## v38.1.3 (2026-12-10)

### Refactor

- **client**: build the waited resource's identity once (PRA-987)
- **client**: extract the resource wait decisions (PRA-987)

## v38.1.2 (2026-12-10)

### Refactor

- **worker**: take the worker command-line arguments as input (PRA-987)

## v38.1.1 (2026-12-09)

### Refactor

- read the wheel refusals and write the renamed wheel within a given expansion budget behind the unchanged public functions (PRA-987)

## v38.1.0 (2026-12-09)

### Feat

- add the unit and integration test layer with its guardrails (PRA-987)

## v38.0.0 (2026-12-07)

### Feat

- delete an organization and poll its status (PRA-521)
- report why an organization bootstrap failed (PRA-518)
- report the stored organization status and slug (PRA-517)

## v37.0.0 (2026-12-06)

### BREAKING CHANGE

- delete_project no longer accepts orphan_resources, takes a
confirmation argument (the project name) for a real delete, and sends no
request body when dry_run is true.

### Feat

- delete a project with its resources (PRA-1073)

## v36.0.0 (2026-11-29)

### BREAKING CHANGE

- uninstall_provider drops the cascade argument.

### Feat

- uninstall a provider without a cascade flag and report its blockers

## v35.1.0 (2026-11-29)

### Feat

- add force delete and list abandoned resources to the project clients

## v35.0.1 (2026-11-29)

### Refactor

- name the identity validator and httpx client for what they hold (PRA-1061)
- drop habitual leading underscores (PRA-1061)

## v35.0.0 (2026-11-29)

### Refactor

- remove the unused ProviderDeleteResult model (PRA-824)

## v34.0.0 (2026-11-26)

### BREAKING CHANGE

- PROTOCOL_VERSION is 10. A host speaking protocol 9
refuses a provider built on this SDK, and a host on protocol 10 needs
every provider rebuilt on it.

### Feat

- add the deactivating lifecycle state (PRA-502)

## v33.0.1 (2026-11-24)

### Fix

- **files**: wait out file_delete_in_progress in upload_file

## v33.0.0 (2026-11-21)

### BREAKING CHANGE

- Sensitive, SensitiveField, SensitiveDependency,
ImmutableSensitiveField and SensitiveOutput are removed; declare secrets as
Field[SecretStr] (config) or SecretStr (outputs) and read them with
.get_secret_value(). Schemas no longer carry "sensitive": true.
PROTOCOL_VERSION is 9, so hosts speaking protocol 8 refuse this SDK's workers.

### Feat

- mark secrets with format password and publish serialization-mode schemas (PRA-505B)

## v32.2.0 (2026-11-21)

### Feat

- **models**: carry the protocol_newer_than_host and memory_exceeded admission failure categories (PRA-1015)

## v32.1.0 (2026-11-21)

### Feat

- **worker**: name each resolved file by the reference it was signed for (PRA-1020)

## v32.0.1 (2026-11-21)

### Fix

- **worker**: resolve dependencies declared through type aliases (PRA-1027)

### Refactor

- **worker**: unwrap nested aliases and Annotated in dependency fields (PRA-1027)

## v32.0.0 (2026-11-21)

### BREAKING CHANGE

- upload_file takes a source and returns FileMetadata over
the JSON declaration route; WheelUploadAddress, WheelUploadOutcome,
WheelUploadError and WheelUploadExpiredError are renamed UploadAddress,
UploadOutcome, UploadError and UploadExpiredError.

### Feat

- upload project files straight to storage (PRA-1021)

## v31.0.0 (2026-11-20)

### BREAKING CHANGE

- PROTOCOL_VERSION is 8; a host speaking 7 refuses this worker.

### Feat

- **protocol**: stream followed resource logs over protocol 8 (PRA-479)

## v30.1.2 (2026-11-20)

### Refactor

- **protocol**: own the config reference markers in the protocol package (PRA-574)

## v30.1.1 (2026-11-20)

### Fix

- **client**: remove methods that call routes the API does not serve

## v30.1.0 (2026-11-18)

### Feat

- add API key client methods (PRA-983)

## v30.0.0 (2026-11-13)

### BREAKING CHANGE

- the worker's --socket <path> option is removed. The host
spawns the worker as `python -m pragma_sdk.worker --socket-descriptor <n>`,
naming the inherited descriptor its end of the socket pair arrives on; a
host passing --socket no longer starts a worker.

### Feat

- **worker**: serve the host over an inherited socket descriptor

## v29.2.0 (2026-11-12)

### Feat

- filter list_resources by health (PRA-860)

## v29.1.0 (2026-11-12)

### Feat

- add get_resource_vitals to both clients (PRA-855)

## v29.0.0 (2026-11-12)

### BREAKING CHANGE

- `Resource.health()` and `HealthStatus` are removed; the
worker serves `resource_vitals` instead of `resource_health`, the
capability field is `vitals`, and protocol 7 is the only version offered.

### Feat

- rename the provider-reported health check to vitals (PRA-855)

## v28.0.0 (2026-11-12)

### BREAKING CHANGE

- PragmaClient.upload_file and AsyncPragmaClient.upload_file
are removed; call client.project(project_id).upload_file(...).

### Feat

- upload_file moves to the project handle (PRA-593)

## v27.7.0 (2026-11-12)

### Feat

- list a resource's history (PRA-859)

## v27.6.0 (2026-11-12)

### Feat

- broker child applies and reads in ProviderHarness (PRA-893)
- read resolved config values typed through Resource.resolved (PRA-917)

## v27.5.0 (2026-11-08)

### Feat

- carry a resource schema's serving flag (PRA-908)

## v27.4.1 (2026-11-08)

### Fix

- **worker**: run default-executor work in a copy of the submitting context (PRA-937)

## v27.4.0 (2026-11-08)

### Feat

- share the recovery guidance failure reasons end with (PRA-896)

## v27.3.0 (2026-11-07)

### Feat

- add public auth_token and organization status accessors (PRA-469)

## v27.2.0 (2026-11-07)

### Feat

- add organization member and account deletion client methods (PRA-851)

## v27.1.0 (2026-11-07)

### Feat

- **models**: add the dependency_build_failed admission failure category

## v27.0.1 (2026-11-07)

### Fix

- publish a file reference's JSON schema as its applied pragma://files string (PRA-572)

## v27.0.0 (2026-11-07)

### BREAKING CHANGE

- PROTOCOL_VERSION is 6; a host speaking protocol 5 refuses
providers built on this SDK, and ResourceQueryParams requires resolved_files.

### Feat

- logs and health queries carry signed file URLs (protocol 6, PRA-572)

## v26.0.1 (2026-11-07)

### Fix

- refuse an upload address whose port is outside 1 to 65535

## v26.0.0 (2026-11-07)

### BREAKING CHANGE

- EntryPointGroups, ProviderEntryPoint, EntryPointsDistribution, parse_entry_points, build_invalid_entry_point_reference_message, find_provider_entry_point and parse_wheel_provider_package move from pragma_sdk.wheel to pragma_sdk.provider_entry_point.

### Feat

- **wheel_check**: read a wheel's refusal under one expansion budget

### Fix

- **wheel**: bound the central directory in open_wheel_archive

### Refactor

- **wheel**: move the central-directory bound to its own module
- **provider_entry_point**: move entry-point parsing out of wheel

## v25.2.0 (2026-11-07)

### Feat

- **models**: report whether an installation's operation is running

## v25.1.1 (2026-11-07)

### Fix

- answer unknown worker methods and refuse duplicate resource type names (PRA-550)

## v25.1.0 (2026-11-06)

### Feat

- answer an observe that finds an object the resource did not create with already-exists (PRA-598)

## v25.0.0 (2026-11-06)

### BREAKING CHANGE

- protocol 5 is the only protocol the worker offers. Removed
`wait_ready`, `apply(wait=, timeout=)`, `set_owner`, `owner_references`,
`OwnerReference`, `wait_for_state`/`WAIT_FOR_STATE_METHOD`,
`resource_owner` scopes and `TeardownAction.RELEASED`. Every dispatch reply
is a `DispatchResult` (`outputs`, `children_pending`); `ChildResourcePayload`
carries no `project_id`; refused callbacks raise `CallbackRefusedError`
(`CALLBACK_REFUSED_CODE`).

### Feat

- compose resources through owned children (protocol 5, PRA-501)

## v24.1.0 (2026-11-05)

### Feat

- add the translating installation state (PRA-512)

## v24.0.0 (2026-11-05)

### BREAKING CHANGE

- ProviderResponse requires provider_version.

### Feat

- carry the provider version that ran an operation on its reply

## v23.1.0 (2026-11-05)

### Feat

- add the draining and swapping installation states

## v23.0.0 (2026-11-02)

### Feat

- protocol 4 with the operation deadline cap, cancel and heartbeat (PRA-505C)

## v22.0.1 (2026-11-02)

### Fix

- report a resource type without an Outputs class as missing_outputs

## v22.0.0 (2026-11-02)

### BREAKING CHANGE

- the worker speaks only protocol 3. Providers must be
republished on this SDK, and their outputs must validate against their Outputs
class: on_create and on_update return only once on_observe sees the object with
the same outputs.

### Feat

- observe-then-act worker protocol 3

### Fix

- refuse a non-computed resource type without an Outputs class

## v21.1.0 (2026-11-01)

### Feat

- name a dependent a delete fails in the teardown impact

## v21.0.0 (2026-11-01)

### BREAKING CHANGE

- retry_dead_letter_event and retry_all_dead_letter_events are removed from both clients; the API no longer serves them.

### Feat

- remove the dead-letter retry methods (PRA-500)

## v20.0.0 (2026-10-30)

### BREAKING CHANGE

- PROTOCOL_VERSION is 2 and the worker offers only it; a
host on protocol 1 cannot run SDK 20 providers. DispatchParams and
ResourceQueryParams no longer carry `provider`.

### Feat

- stamp resources with their defining provider over protocol 2 (PRA-511)

## v19.0.0 (2026-10-28)

### BREAKING CHANGE

- deploy_provider, get_deployment_status and the
upgrade_policy install option are removed with the endpoints behind
them; follow an operation with list_provider_history instead.

### Feat

- installation lifecycle states and history (PRA-510)

## v18.0.0 (2026-10-18)

### BREAKING CHANGE

- upload_provider_wheel(operation_id, wheel_path) ->
ProviderVersion is now upload_provider_wheel(wheel_upload, wheel_path) ->
WheelUploadOutcome, and wheels go to the signed address instead of the
API. It needs a hub that answers declarations with wheel_upload.

### Feat

- rename the provider wheel and upload it straight to storage

## v17.0.1 (2026-10-15)

### Fix

- **wheel**: name the wheel in every error reading its declaration

## v17.0.0 (2026-10-15)

### BREAKING CHANGE

- the single-step multipart publish, VersionStatus.PENDING
and AdmissionFailureCategory.UPLOAD_FAILED are removed. Callers move to
declare_provider_version and upload_provider_wheel, or keep using
publish_provider_version.

### Feat

- publish provider versions as a declaration, then a wheel upload

## v16.0.0 (2026-10-06)

### BREAKING CHANGE

- publish_provider no longer takes name, version, schemas
or metadata, and a 409 raises httpx.HTTPStatusError instead of the
removed ProviderVersionConflictError. VersionStatus BUILDING and YANKED
are replaced by PENDING. ProviderVersion.package_name becomes
distribution_name and package; entrypoint, source_hash and build_id are
removed. ProviderVersionMetadata, BuildInfo, BuildStatus and PushResult
are removed.

### Feat

- **client**: publish a provider from its wheel alone and follow its admission

## v15.0.0 (2026-10-02)

### BREAKING CHANGE

- discovery returns only resource types defined inside the
provider's own package and registered on its Provider; imported and
unregistered resource classes are left out. wait_for_resource_state
returns only lifecycle_state and outputs, and a failed or timed-out host
wait raises RuntimeError. MissingObserveError takes (resource,
module_name). EventType moves to pragma_sdk.types. Dependency-resolution
log events are renamed.

### Feat

- **worker**: move the provider worker and its protocol into the SDK

## v14.0.0 (2026-10-01)

### BREAKING CHANGE

- non-computed resource types must implement on_observe,
or importing the provider package fails at registration.

### Feat

- **provider**: make handlers observe-then-act with a mandatory on_observe

## v13.0.0 (2026-08-31)

### BREAKING CHANGE

- a wait_deleted call on a name that never existed raises
httpx.HTTPStatusError instead of returning immediately.

### Feat

- **client**: poll wait_deleted for DELETED state instead of 404 absence
- **types**: add DELETED terminal lifecycle state

## v12.0.0 (2026-08-28)

### BREAKING CHANGE

- deactivate_resource drops the model= parameter and returns
TeardownResponse; delete_resource returns TeardownResponse instead of None;
waiter timeout=0 now means wait forever instead of failing immediately.
Requires a Pragmatiks API with teardown dry-run support (pragma-os 23ccb4db).

### Feat

- teardown dry-run and impact list, wait_deleted, forever timeouts, lifecycle event stream

## v11.1.0 (2026-08-17)

### Feat

- **client**: wait_deactivated helper for resources

## v11.0.0 (2026-07-24)

### Feat

- align project models with the API contract

## v10.0.0 (2026-07-22)

### BREAKING CHANGE

- ResourceTier enum, ProviderInstallation.resource_tier,
and the install_provider resource_tier parameter are removed.

### Feat

- remove the ResourceTier concept

## v9.0.1 (2026-07-22)

### Fix

- **ci**: dispatch sdk updates to pragma-providers

## v9.0.0 (2026-07-22)

### BREAKING CHANGE

- ProviderAuthor.kind is removed and
ProviderAuthor.organization_id is now required.

### Fix

- realign ProviderAuthor with the catalog API response

## v8.0.0 (2026-07-20)

### BREAKING CHANGE

- ProviderVersion drops wheel_url, image_url,
runtime_image, and runtime_version (none were ever populated by the
API). Adds wheel_sha256 (str | None) and package_name (str | None) to
match the actual API response fields.

### Feat

- realign ProviderVersion with the wheel-registry API response

## v7.0.0 (2026-07-20)

### BREAKING CHANGE

- All agent, task/board, assist, and LLM-settings client
methods, models, and enums are removed. Consumers using these surfaces must
migrate off them; they map to platform features that no longer exist.

### Feat

- remove retired platform-agent, tasks, and LLM-settings surfaces

## v6.0.0 (2026-07-19)

### BREAKING CHANGE

- register_provider_version and
RegisterProviderVersionRequest are removed (the POST /provider-versions
endpoint no longer exists); get_organization(organization_id) is
replaced by get_current_organization(); OrganizationStatus is realigned
to the API's real values (bootstrapping, ready, bootstrap_failed,
deactivating, deleted — 'active' removed); ProviderVersion.runtime_version
is now optional.

### Feat

- publish provider versions by wheel upload

## v5.0.0 (2026-05-26)

### BREAKING CHANGE

- pragma_sdk.provider.extract_schemas is removed.
Consumers must switch to load_provider_schemas. pragma-cli rename
to follow in a separate Linear issue.

### Refactor

- rename extract_schemas, drop dead code (PRA-439) (#49)

## v4.2.0 (2026-05-25)

### Feat

- **sdk**: add FileRef / FileField for signed-URL consumption (PRA-370 SDK half) (#48)

## v4.1.0 (2026-05-15)

### Feat

- **provider**: re-export extract_schemas (#46)

## v4.0.0 (2026-05-06)

### BREAKING CHANGE

- PragmaClient.publish_provider is removed. Callers
must now build, upload, and hash the wheel themselves and call
register_provider_version with the resulting URL and digest.

### Feat

- register-only provider version API, drop wheel upload (PRA-380) (#41)

## v3.0.0 (2026-05-05)

### BREAKING CHANGE

- ``PragmaClient.publish_provider`` /
``AsyncPragmaClient.publish_provider`` now take ``provider_dir``
instead of a ``tarball`` and namespaced ``provider_name``.
``get_publish_status`` and ``stream_publish_logs`` are removed.

### Feat

- migrate publish_provider to wheel-based provider-versions endpoint (PRA-376) (#40)

## v2.0.0 (2026-04-27)

### BREAKING CHANGE

- PerformanceProfile enum values are now LOW/MEDIUM/HIGH instead of FAST/BALANCED/REASONING. This separates the profile axis (low/medium/high) from the model tier axis (fast/balanced/reasoning) in the platform's 3x3 catalog matrix.

### Feat

- rename PerformanceProfile values from fast/balanced/reasoning to low/medium/high (#37)

## v1.6.0 (2026-04-27)

### Feat

- add task-board AI assist models and client methods (PRA-329) (#36)

## v1.5.0 (2026-04-25)

### Feat

- add task graph models and client methods

## v1.4.1 (2026-04-25)

### Fix

- **ci**: detect new commitizen no-commits output (#34)

## v1.4.0 (2026-04-24)

### Feat

- kind-based ProviderAuthor + prefix/name split + delete TrustTier (PRA-369) (#32)

## v1.3.0 (2026-04-22)

### Feat

- **sdk**: allow ProviderAuthor.organization_id to be None for platform-owned providers (PRA-361) (#31)

## v1.2.0 (2026-04-20)

### Feat

- **sdk**: add wait/timeout kwargs to Resource.apply() (#30)

## v1.1.0 (2026-04-14)

### Feat

- **sdk**: add orphan_resources field and ProjectHasResourcesError

## v1.0.0 (2026-04-14)

### BREAKING CHANGE

- Resources now require project_id at construction time.
The flat slash-based identifier format is gone -- use
ResourceIdentity.canonical / ResourceIdentity.parse. Top-level resource
methods on PragmaClient / AsyncPragmaClient are removed; route resource
operations through `client.project(project_id)`. All downstream
consumers (pragma-os API, pragma-cli, pragma-providers, and the web
TypeScript mirror) must update to the new surface before upgrading.

### Feat

- **sdk**: canonical resource identity and project foundation (#29)

## v0.36.0 (2026-04-12)

### Feat

- **sdk**: add LLM catalog, organization settings, and client methods
- **sdk**: add managed_by ownership field to Resource base

## v0.35.0 (2026-04-11)

### Feat

- add agent models (AgentType, AgentInstance, Task, enums)

## v0.34.1 (2026-04-04)

### Refactor

- remove direct provider cascade from SDK publish

## v0.34.0 (2026-04-03)

### Feat

- add icon_url parameter to publish_provider

## v0.33.1 (2026-04-03)

### Fix

- default API URL to production instead of localhost

## v0.33.0 (2026-03-27)

### Feat

- add on_copy and on_patch optional lifecycle methods to Resource (PRA-286) (#26)

## v0.32.4 (2026-03-25)

### Fix

- **ci**: pull --rebase before push to prevent race conditions

## v0.32.3 (2026-03-25)

### Refactor

- remove provider identity from Python classes (PRA-269)

## v0.32.2 (2026-03-19)

### Fix

- remove force parameter from publish_provider (#25)

## v0.32.1 (2026-03-18)

### Fix

- use query params for resource get/delete/deactivate methods (#24)

## v0.32.0 (2026-03-17)

## v0.30.0 (2026-03-16)

### Feat

- expose resource ID as provider/resource/name (#21)

## v0.29.1 (2026-03-16)

### Fix

- unset VIRTUAL_ENV in ty pre-commit hook (#20)

## v0.29.0 (2026-03-16)

### Feat

- add deactivate_resource method to sync and async clients (#19)

## v0.28.0 (2026-03-16)

### Feat

- add config parameter to install_provider for provider-level env vars (#17)
- provider migration framework (PRA-226) (#14)

### Refactor

- rename provider models and client methods (PRA-253) (#15)

## v0.26.0 (2026-03-04)

## v0.25.0 (2026-03-04)

### Feat

- forward ref validation + Resource description field (PRA-139, PRA-141) (#12)

## v0.24.0 (2026-03-03)

### Feat

- add Sensitive field type for schema-driven masking (PRA-227) (#11)

## v0.23.0 (2026-03-01)

### Feat

- add ImmutableField and ImmutableDependency type annotations (PRA-225) (#10)

## v0.22.0 (2026-02-27)

### Feat

- add metadata fields to publish_provider() for store auto-create (#9)

## v0.21.1 (2026-02-26)

### Refactor

- unify provider API surface with org/name namespacing (#8)

## v0.21.0 (2026-02-24)

### Feat

- add store SDK models and client methods (#7)

## v0.20.0 (2026-02-24)

### Feat

- add extract_metadata() for provider store metadata (PRA-193) (#6)

## v0.19.0 (2026-02-23)

### Feat

- add WAITING and DELETING lifecycle states (#5)

## v0.18.0 (2026-01-31)

### Feat

- add upload_file method to PragmaClient

## v0.17.1 (2026-01-31)

### Fix

- **models**: normalize slashes in resource IDs (#3)

## v0.17.0 (2026-01-30)

### Feat

- add owner context for automatic owner_references (#2)

## v0.16.0 (2026-01-29)

### Feat

- trigger pragma-os update on SDK publish
- export API consumer types from top-level module

## v0.15.6 (2026-01-28)

### Refactor

- split models into package and align tooling (#1)

## v0.15.5 (2026-01-25)

### Fix

- **ci**: detect actual version change before publishing

## v0.15.4 (2026-01-25)

### Fix

- **ci**: detect actual version change before publishing

## v0.15.3 (2026-01-25)

### Fix

- **ci**: correct repo names for cross-repo triggers

## v0.15.2 (2026-01-22)

### Fix

- read [tool.pragma] package for schema extraction

## v0.15.1 (2026-01-16)

### Fix

- remove comments violating no-comments policy

## v0.15.0 (2026-01-16)

### Feat

- **sdk**: add subresource support with OwnerReference, apply(), wait_ready()

## v0.14.0 (2026-01-16)

### Feat

- **sdk**: add is_field_ref_marker() for reactive FieldReferences

## v0.13.0 (2026-01-16)

### Feat

- **sdk**: add is_dependency_marker utility function

## v0.12.0 (2026-01-16)

### Feat

- add Dependency[T] generic type for whole-instance resource access

## v0.11.0 (2026-01-16)

### Feat

- Add list_resource_types method to SDK clients

## v0.10.3 (2026-01-15)

### Refactor

- use BuildInfo for build status responses

## v0.10.2 (2026-01-15)

### Refactor

- hide internal details from API responses

## v0.10.1 (2026-01-15)

### Refactor

- simplify ProviderDeleteResult to hide internal details

## v0.10.0 (2026-01-15)

### Feat

- add ProviderStatus model with minimal user-facing fields

## v0.9.0 (2026-01-15)

### Feat

- **sdk**: change deploy_provider to accept version instead of image

## v0.8.0 (2026-01-15)

### Feat

- **provider**: add schema extraction module

## v0.7.0 (2026-01-15)

### Feat

- **sdk**: add UserInfo model and get_me method

## v0.6.0 (2026-01-14)

### Feat

- add provider list, rollback, status, and builds methods

## v0.5.0 (2026-01-14)

### Feat

- update PushResult to use CalVer version instead of build_id

## v0.4.0 (2026-01-14)

### Feat

- add ProviderDeleteResult model and delete_provider client method

## v0.3.1 (2026-01-13)

### Fix

- add pypi environment for trusted publisher

## v0.3.0 (2026-01-13)

### Feat

- add PyPI publishing with trusted publisher

## v0.2.1 (2026-01-13)

### Refactor

- use absolute imports instead of relative

## v0.2.0 (2026-01-12)

### Feat

- trigger CLI update on SDK release

## v0.1.3 (2026-01-12)

### Fix

- **ci**: only upload .tar.gz and .whl to release

## v0.1.2 (2026-01-12)

### Fix

- ensure trailing newline in README

## v0.1.1 (2026-01-12)

### Fix

- update README to use correct project name

## v0.1.0 (2026-01-12)

### Feat

- initial SDK release
