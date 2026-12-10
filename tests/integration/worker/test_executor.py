"""Integration tests of the worker's default executor running work in pool threads."""

import asyncio
import threading

from pragma_sdk.worker.executor import RequestScopedExecutor, request_correlation_id, request_scope


def await_release(release: threading.Event) -> int | None:
    """Block until released, then report the request the work runs under.

    Args:
        release: Event the test sets to let the work end.

    Returns:
        The correlation id of the active request scope, or ``None``.
    """
    release.wait()

    return request_correlation_id.get()


async def test_work_under_request_is_waited_for(request_scoped_executor: RequestScopedExecutor):
    """Work submitted under a request runs in the request's context, and waiting for the request counts it."""
    release = threading.Event()

    with request_scope(7):
        work = request_scoped_executor.submit(await_release, release)

    waiting = asyncio.create_task(request_scoped_executor.wait_for_work(7))
    asyncio.get_running_loop().call_soon(release.set)

    counted = await waiting

    assert counted == 1
    assert work.result() == 7
    assert request_scoped_executor.snapshot_work(7) == []


def test_work_outside_request_is_unrecorded(request_scoped_executor: RequestScopedExecutor):
    """Work submitted outside any request runs without a request and is recorded under none."""
    release = threading.Event()
    work = request_scoped_executor.submit(await_release, release)
    recorded = dict(request_scoped_executor.recorded_futures)
    release.set()

    assert (recorded, work.result()) == ({}, None)
