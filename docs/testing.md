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

- One test file per source file: `tests/<layer>/<sub>/test_<name>.py` tests `src/pragma_sdk/<sub>/<name>.py`, and `scripts/tests/<layer>/<sub>/test_<name>.py` tests `scripts/<sub>/<name>.py`. A layer holds only `conftest.py` and such test files, with no `__init__.py`, and nothing but the two layers sits under `tests/` or `scripts/tests/`. `mise run check:test-files` fails otherwise, so deleting a source file or script orphans its test file loudly.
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
