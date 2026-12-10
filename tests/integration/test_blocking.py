"""Integration tests of running blocking work on a worker thread off the event loop."""

import asyncio
import threading

import pytest

from pragma_sdk.blocking import run_in_worker_thread


async def test_worker_thread_result_is_returned():
    """The caller gets what the function returns on its worker thread, called with the caller's arguments."""
    assert await run_in_worker_thread(int, "17", base=8) == 15


async def test_cancelled_caller_waits_for_worker_thread():
    """A cancelled caller is cancelled once its thread returned, with what the thread raised as the context."""
    loop = asyncio.get_running_loop()
    started = loop.create_future()
    release = threading.Event()

    def block_until_released() -> None:
        """Signal the start, then block until released.

        Raises:
            LookupError: Always, once released.
        """
        loop.call_soon_threadsafe(started.set_result, None)
        release.wait()
        raise LookupError("source not found")

    caller = asyncio.create_task(run_in_worker_thread(block_until_released))
    await started
    caller.cancel()
    release.set()

    with pytest.raises(asyncio.CancelledError) as error_info:
        await caller

    assert isinstance(error_info.value.__context__, LookupError)
