"""Unit tests of the worker's default executor when a request recorded no work."""

from concurrent.futures import Future

from pragma_sdk.worker.executor import RequestScopedExecutor


def test_forgetting_unrecorded_work_is_ignored(request_scoped_executor: RequestScopedExecutor):
    """Forgetting work under a request that recorded none leaves nothing recorded."""
    request_scoped_executor.forget_work(7, Future())

    assert request_scoped_executor.snapshot_work(7) == []


async def test_waiting_without_recorded_work_counts_nothing(request_scoped_executor: RequestScopedExecutor):
    """Waiting for a request that recorded no work ends at once, counting no work."""
    assert await request_scoped_executor.wait_for_work(7) == 0
