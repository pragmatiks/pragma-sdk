# Testing

The SDK and its repository scripts carry a unit and an integration test layer under guardrails: no test doubles, one test file per source file or script, a redundancy check and a run ceiling per layer. Neither layer needs Docker or any service.

## Commands

- `mise run test` runs `mise run test:unit`, then `mise run test:integration`. Tests run only through these tasks; each fails when its layer holds no test.
- `mise run check` checks the test layout (`mise run check:test-files`) and lints and type checks the tests with the rest of the code. `mise run check:lint` runs the Pragmatiks semgrep rules over `src`, `scripts` and `tests`.
- The `Unit and integration tests` job of `.github/workflows/ci.yaml` runs `mise run test` on every pull request and every push to `main`, beside `Check, pre-commit and lint`. Its 15-minute timeout ends a hang.

## Layers

- `tests/unit` covers pure decision functions (naming and parsing rules, validation, refusals, state transitions) and the provider harness, which runs lifecycle methods in memory. Its tests are `small`: network, filesystem, subprocesses and sleeping fail them, and so does a test over 1 s.
- `tests/integration` covers the SDK's own I/O against real local OS resources, in-process: files under `tmp_path` (wheel reads, renames, upload sources), real socket pairs (worker protocol frames). Its tests are `medium`: they reach only localhost and fail over 5 minutes.
- `scripts/tests/unit` and `scripts/tests/integration` hold the tests of the Python scripts under `scripts/`, by the same rules; each layer task runs them beside the matching SDK layer. pytest's `pythonpath = ["scripts"]` lets a test import a script by its bare module name (`import check_test_files`), and a test calls the script's functions in-process, never through a `python` subprocess.
- The root `conftest.py` marks every test under `tests/unit` or `scripts/tests/unit` `small` and every one under `tests/integration` or `scripts/tests/integration` `medium` at collection, and pytest-test-categories enforces the limits in strict mode. A test anywhere else stops the run, and a hand-added size marker is a second one, which also stops it. The plugin's suite distribution targets are not enforced.
- No fake HTTP server and no external service. The HTTP calls of the clients (`PragmaClient`, `AsyncPragmaClient`, file uploads, log follow) have no test here: the hub's integration layer covers them, running against a local SDK checkout when `PRAGMA_SDK_DIRECTORY` is set in pragma-os. Their pure request builders and answer parsers are unit-tested in `tests/unit`.

## Layout

- One test file per source file, except those listed under [Stays untested](#stays-untested): `tests/<layer>/<sub>/test_<name>.py` tests `src/pragma_sdk/<sub>/<name>.py`, and `scripts/tests/<layer>/<sub>/test_<name>.py` tests `scripts/<sub>/<name>.py`. A layer holds only `conftest.py` and such test files, with no `__init__.py`, and nothing but the two layers sits under `tests/` or `scripts/tests/`. `mise run check:test-files` fails otherwise, so deleting a source file or script orphans its test file loudly.
- Every Python script under `scripts/` outside `scripts/tests/` has a test file in at least one layer, with no exemption; `mise run check:test-files` names the missing file of a script without one.
- Tests are module-level functions; a test file defines no class.
- Every test has a one-line docstring and no comments, and its name holds no `_and_` or `_or_`.
- Imports sit at module level (ruff `PLC0415`), so they happen at collection, outside every test.

## No test doubles

- ruff `TID251` bans importing `unittest.mock`, `mock`, `pytest_mock`, `pytest.MonkeyPatch`, `freezegun`, `time_machine`, `respx`, `responses`, `pytest_httpx`, `aioresponses` and `asynctest` everywhere, through `mise run check` and pre-commit.
- The semgrep rule `pra-no-test-double-fixture` from `pragmatiks-lint` bans requesting the `monkeypatch` or `mocker` fixtures, as a parameter, through `pytest.mark.usefixtures` or through `request.getfixturevalue`, via `mise run check:lint`, which CI runs in `mise run check:ci`.

## Redundancy

A test that covers nothing new fails its layer. Each layer runs under branch coverage of `pragma_sdk` and the scripts under `scripts/`, with one coverage context per test, into its own `.coverage.<layer>` file; once pytest passes, `scripts/check_test_redundancy.py` (a byte-identical copy of the hub's) compares the tests by the arcs their run phase covers. Tests are visited fewest arcs first, then by test id, and a test is flagged when every arc it covers is still covered by another kept test, so deleting every flagged test together keeps the layer's coverage. Unit and integration tests are judged apart.

- Only the run phase counts: fixture setup and teardown never make a test unique or redundant, and only `pragma_sdk` and the scripts are measured, with `scripts/tests` omitted, so a test's own lines never count.
- A test drives SDK or script code in its own process. Work done only in a spawned subprocess records no arc in the test's context. Coverage then records no context for it at all, so the redundancy check never sees it and it passes unflagged while covering nothing: review is the only guard against such a test.
- An integration test awaits or cancels every task it starts before it returns; a task left running would credit its arcs to the next test. A timing-dependent path is forced, never left to chance.
- Coverage tracks arcs between lines, so cases that differ only inside one line (a conditional expression, `a or b`) are one arc: one test per such line.

## Ceilings

The unit run fails past 30 s of wall clock and the integration run past 120 s (`--run-ceiling-seconds`, required, enforced by the root `conftest.py`); the per-test limits are the plugin's (1 s `small`, 5 minutes `medium`).

## Stays untested

Every source file under `src/pragma_sdk/` without a test file of its own, other than the packages' `__init__.py` files, which only re-export, with the reason and its covering tests. A file that gains a test file leaves this list in the same pull request. No check enforces this list yet: `mise run check:test-files` checks scripts and orphaned test files only.

* **`declaration/settings.py`:** wiring around pydantic-settings' `BaseSettings`, which owns its one decision: `PRAGMA_PROVIDER_DISTRIBUTION` is required. No test here runs `load_provider_settings`, since setting the variable would patch the environment; the host sets it for every worker and introspection run.
* **`introspection/__main__.py`:** wiring around `introspection/report.py`, tested in `tests/unit/introspection/test_report.py`. It reads the output path from the command line and the provider from the environment, and writes the report to disk.
* **`models/children.py`:** no decision: `ChildrenPending`, a frozen model with no fields. The refusals of it are tested in `tests/unit/provider/test_harness.py` (`test_observe_returning_children_pending_is_refused`, `test_waiting_without_pending_child_is_refused`) and `tests/unit/worker/test_handlers.py` (`test_observe_children_pending_is_refused`, `test_delete_children_pending_is_refused`).
* **`models/enums.py`:** no decision: string enums without methods, and the `SETTLED_VERSION_STATUSES` constant.
* **`models/failure.py`:** no decision: the `RECOVERY_GUIDANCE` constant.
* **`models/file_upload.py`:** no decision: pydantic models and a string enum, whose field constraints pydantic applies.
* **`models/project.py`:** no decision: pydantic models of the project requests and answers.
* **`platform.py`:** no decision: the pydantic `SecretConfig` and `SecretOutputs` models.
* **`protocol/constants.py`:** no decision: the protocol version, method names, error codes and framing limits.
* **`protocol/introspection.py`:** no decision: pydantic models of the introspection report, its outcome discriminated by pydantic. `introspection/report.py` builds them, tested in `tests/unit/introspection/test_report.py`.
* **`types.py`:** no decision: string enums and pydantic models without methods, whose `Literal` fields and `extra="forbid"` pydantic applies.
* **`wheel_upload.py`:** wiring around `storage_upload.py`: it opens the wheel, takes its size and sends it. The request builder and the answer parser are tested in `tests/unit/test_storage_upload.py` (`test_upload_request_sends_signed_headers`, `test_precondition_failure_counts_as_stored`, `test_refusal_without_error_code_names_status`), the chunked read in `tests/unit/test_file_upload.py` (`test_content_md5_hashes_from_start`, `test_short_file_is_reported_changed`). Sending through the transport, opening and closing the file off the event loop and the async chunked read run in no test here, like the other HTTP paths of the clients (Layers).
