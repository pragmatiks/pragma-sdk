"""Unit tests of the correlation of outgoing requests with the responses that answer them."""

import pytest

from pragma_sdk.protocol.pending import PendingResponses


def test_register_outside_running_loop_is_refused():
    """Registering a request outside a running event loop raises RuntimeError."""
    pytest.raises(RuntimeError, PendingResponses().register)


async def test_response_reaches_waiter_of_its_id_alone():
    """Resolving an id delivers the value to that id's waiter alone, and no id is handed out twice."""
    pending = PendingResponses()
    allocated_id = pending.allocate_id()
    first_id, first_future = pending.register()
    second_id, second_future = pending.register()

    delivered = pending.resolve(second_id, {"outputs": None})

    assert delivered is True
    assert second_future.result() == {"outputs": None}
    assert not first_future.done()
    assert len({allocated_id, first_id, second_id}) == 3
    assert set(pending.futures) == {first_id}


async def test_response_without_waiting_future_is_ignored():
    """Resolving an id whose future already completed, like an id never registered, delivers nothing."""
    pending = PendingResponses()
    correlation_id, future = pending.register()
    future.cancel()

    assert pending.resolve(correlation_id, {"outputs": None}) is False
    assert pending.resolve(correlation_id + 1, {"outputs": None}) is False
    assert pending.futures == {}


async def test_discarded_id_is_forgotten_without_completing_its_future():
    """Discarding an id forgets it while its future stays pending."""
    pending = PendingResponses()
    correlation_id, future = pending.register()

    pending.discard(correlation_id)

    assert pending.futures == {}
    assert not future.done()


async def test_failing_all_fails_every_open_future():
    """Failing all sets the error on every open future, leaves completed ones untouched and forgets every id."""
    pending = PendingResponses()
    _, cancelled_future = pending.register()
    _, open_future = pending.register()
    cancelled_future.cancel()
    error = ConnectionError("Connection closed")

    pending.fail_all(error)

    assert open_future.exception() is error
    assert cancelled_future.cancelled()
    assert pending.futures == {}
