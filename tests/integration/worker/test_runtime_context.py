"""Integration tests of the runtime context forwarding a dispatch's callbacks to the host over a socket pair."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from pydantic import ValidationError

from pragma_sdk.exceptions import CallbackRefusedError
from pragma_sdk.protocol.constants import CALLBACK_REFUSED_CODE, INTERNAL_ERROR_CODE
from pragma_sdk.protocol.frames import Envelope
from pragma_sdk.worker.runtime_context import RuntimeContextProxy


type AnswerCallback = Callable[[dict[str, Any]], Awaitable[Envelope]]

CHILD = {"provider": "acme/parts", "resource": "part", "name": "frame-part", "config": {"size": 3}}
"""A child resource as ``Resource.apply`` builds it."""


async def test_refused_callback_raises_host_message(
    runtime_context_proxy: RuntimeContextProxy, answer_callback: AnswerCallback
):
    """A callback the host refuses raises CallbackRefusedError whose text is the host's message alone."""
    applying = asyncio.create_task(runtime_context_proxy.apply_resource(CHILD))
    await answer_callback({"error": {"code": CALLBACK_REFUSED_CODE, "message": "Applies are paused."}})

    with pytest.raises(CallbackRefusedError) as caught:
        await applying

    assert str(caught.value) == "Applies are paused."


async def test_failed_callback_raises_runtime_error(
    runtime_context_proxy: RuntimeContextProxy, answer_callback: AnswerCallback
):
    """A callback the host reports failed with another code raises RuntimeError naming the method and code."""
    reading = asyncio.create_task(runtime_context_proxy.read_resource("acme/parts", "part", "frame-part"))
    await answer_callback({"error": {"code": INTERNAL_ERROR_CODE, "message": "Store unavailable."}})

    with pytest.raises(RuntimeError) as caught:
        await reading

    assert str(caught.value) == f"Callback read_resource failed ({INTERNAL_ERROR_CODE}): Store unavailable."


async def test_malformed_read_result_raises_runtime_error(
    runtime_context_proxy: RuntimeContextProxy, answer_callback: AnswerCallback
):
    """A read answered with a result that is no read result raises RuntimeError saying so."""
    reading = asyncio.create_task(runtime_context_proxy.read_resource("acme/parts", "part", "frame-part"))
    await answer_callback({"result": {"resource": {"lifecycle_state": "ready"}}})

    with pytest.raises(RuntimeError, match="^Callback read_resource returned a malformed result: "):
        await reading


async def test_callback_over_closed_connection_raises_runtime_error(
    runtime_context_proxy: RuntimeContextProxy,
    worker_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter],
):
    """A callback that cannot be written to the host raises RuntimeError and leaves no callback pending."""
    _, writer = worker_streams
    writer.close()
    await writer.wait_closed()

    with pytest.raises(RuntimeError, match="^Callback apply_resource failed: "):
        await runtime_context_proxy.apply_resource(CHILD)

    assert runtime_context_proxy.pending_responses.futures == {}


async def test_child_with_unknown_key_is_refused_unsent(runtime_context_proxy: RuntimeContextProxy):
    """A child carrying a key the child payload does not declare is refused before any callback is registered."""
    with pytest.raises(ValidationError):
        await runtime_context_proxy.apply_resource({**CHILD, "owner": "frame"})

    assert runtime_context_proxy.pending_responses.next_id == 0
