"""Integration tests of the worker session serving a provider to a host over a connected socket pair."""

import asyncio
import json
import struct
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from pragma_sdk.declaration.provider import load_package_catalog_names
from pragma_sdk.protocol.codec import MalformedFrameError
from pragma_sdk.protocol.constants import (
    ALREADY_EXISTS_CODE,
    CANCELLED_CODE,
    FOLLOW_LOGS_UNSUPPORTED_CODE,
    INTERNAL_ERROR_CODE,
    INVALID_PARAMS_CODE,
    MAXIMUM_FRAME_BYTES,
    METHOD_NOT_FOUND_CODE,
    PROTOCOL_VERSION,
    UNSUPPORTED_PROTOCOL_CODE,
)
from pragma_sdk.protocol.frames import Envelope
from pragma_sdk.worker.session import (
    HANDLER_EXITED_MESSAGE,
    REQUEST_CANCELLED_MESSAGE,
    RESULT_NOT_SERIALIZABLE_MESSAGE,
    RESULT_TOO_LARGE_MESSAGE,
    HandshakeError,
    WorkerSession,
)


type Send = Callable[..., Awaitable[None]]
type Receive = Callable[[], Awaitable[Envelope]]
type FailHandshake = Callable[..., Awaitable[HandshakeError]]
type Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]


def build_handshake_result(
    distribution: str = "acme-parts", protocol_version: int = PROTOCOL_VERSION, heartbeat_interval_seconds: float = 3600
) -> dict:
    """Build the success answering the worker's handshake.

    Args:
        distribution: Distribution the host names a catalog name for.
        protocol_version: Protocol version the host accepts.
        heartbeat_interval_seconds: Seconds between two heartbeats.

    Returns:
        The success frame body, answering correlation id 0.
    """
    return {
        "jsonrpc": "2.0",
        "id": 0,
        "result": {
            "protocol_version": protocol_version,
            "distribution_catalog_names": {distribution: "acme/parts"},
            "heartbeat_interval_seconds": heartbeat_interval_seconds,
        },
    }


def build_request(correlation_id: int, method: str, params: Any) -> dict:
    """Build a request from the host.

    Args:
        correlation_id: Correlation id of the request.
        method: Method name.
        params: Request parameters.

    Returns:
        The request frame body.
    """
    return {"jsonrpc": "2.0", "id": correlation_id, "method": method, "params": params}


def build_cancel(correlation_id: Any) -> dict:
    """Build the host's cancel of a request.

    Args:
        correlation_id: Correlation id the cancel names.

    Returns:
        The cancel notification body.
    """
    return {"jsonrpc": "2.0", "method": "cancel", "params": {"correlation_id": correlation_id}}


def build_target(resource: str, config: dict[str, Any]) -> dict[str, Any]:
    """Build the resource a request acts on, named ``frame`` in project ``shop``.

    Args:
        resource: Resource type name.
        config: The resource's config.

    Returns:
        The resource payload.
    """
    return {"project_id": "shop", "resource": resource, "name": "frame", "config": config, "tags": None}


def build_dispatch(correlation_id: int, event_type: str, resource: str, config: dict[str, Any]) -> dict:
    """Build a dispatch of a lifecycle event.

    Args:
        correlation_id: Correlation id of the dispatch.
        event_type: ``CREATE``, ``UPDATE`` or ``DELETE``.
        resource: Resource type name.
        config: The resource's config.

    Returns:
        The dispatch request body.
    """
    params = {
        "event_type": event_type,
        "target": build_target(resource, config),
        "previous_config": None,
        "resolved_files": {},
    }

    return build_request(correlation_id, "dispatch", params)


def build_query(correlation_id: int, method: str, resource: str, config: dict[str, Any], tail: int = 10) -> dict:
    """Build a logs, vitals or log-follow query.

    Args:
        correlation_id: Correlation id of the query.
        method: Method name.
        resource: Resource type name.
        config: The resource's config.
        tail: Number of most recent entries asked for.

    Returns:
        The query request body.
    """
    params = {"target": build_target(resource, config), "since": None, "tail": tail, "resolved_files": {}}

    return build_request(correlation_id, method, params)


PROBE_CORRELATION_ID = 8
"""Correlation id of the probe request."""


def build_probe() -> dict:
    """Build a logs query whose answer is the next frame the worker writes after ignoring a frame sent before it.

    Returns:
        The probe request body, with correlation id ``PROBE_CORRELATION_ID``.
    """
    return build_query(PROBE_CORRELATION_ID, "resource_logs", "part", {"size": 3}, tail=1)


async def test_handshake_refused_by_host_fails(worker_session: WorkerSession, fail_handshake: FailHandshake):
    """A host answering the handshake with an error fails the handshake as refused, naming the host's message."""
    error = await fail_handshake(
        worker_session,
        {"jsonrpc": "2.0", "id": 0, "error": {"code": UNSUPPORTED_PROTOCOL_CODE, "message": "No common version"}},
    )

    assert (error.reason, str(error)) == ("refused", "Host refused the handshake: No common version")


async def test_handshake_result_malformed_fails(worker_session: WorkerSession, fail_handshake: FailHandshake):
    """A handshake result that is not a handshake result fails the handshake as malformed."""
    error = await fail_handshake(worker_session, {"jsonrpc": "2.0", "id": 0, "result": {"protocol_version": 10}})

    assert error.reason == "malformed_result"


async def test_handshake_accepting_version_not_offered_fails(
    worker_session: WorkerSession, fail_handshake: FailHandshake
):
    """A host accepting a protocol version the worker did not offer fails the handshake."""
    error = await fail_handshake(worker_session, build_handshake_result(protocol_version=PROTOCOL_VERSION + 1))

    assert error.reason == "version_not_offered"


async def test_handshake_without_served_distribution_fails(
    worker_session: WorkerSession, fail_handshake: FailHandshake
):
    """A host naming no catalog name for the served distribution fails the handshake."""
    error = await fail_handshake(worker_session, build_handshake_result(distribution="acme-other"))

    assert error.reason == "distribution_not_cataloged"


async def test_handshake_naming_uninstalled_distribution_fails(
    build_worker_session: Callable[..., WorkerSession], fail_handshake: FailHandshake
):
    """A cataloged distribution the worker cannot load as a provider fails the handshake."""
    session = build_worker_session(load_package_catalog_names)

    error = await fail_handshake(session, build_handshake_result())

    assert error.reason == "distribution_not_loadable"


async def test_handshake_answered_with_request_fails(worker_session: WorkerSession, fail_handshake: FailHandshake):
    """A host answering the handshake with a request instead of its response fails the handshake."""
    error = await fail_handshake(worker_session, build_request(1, "handshake", {}))

    assert error.reason == "unexpected_frame"


async def test_handshake_answered_with_unreadable_frame_fails(
    worker_session: WorkerSession, fail_handshake: FailHandshake
):
    """A host answering the handshake with a frame that is not a JSON-RPC message fails the handshake."""
    error = await fail_handshake(worker_session, ["not", "a", "message"])

    assert (error.reason, str(error)) == ("unexpected_frame", "Host answered the handshake with an unreadable frame")


async def test_handshake_closed_by_host_fails(worker_session: WorkerSession, fail_handshake: FailHandshake):
    """A host closing the connection instead of answering fails the handshake as closed."""
    error = await fail_handshake(worker_session)

    assert error.reason == "closed"


async def test_accepted_handshake_serves_heartbeats_until_disconnect(
    worker_session: WorkerSession, host_streams: Streams, send_to_worker: Send
):
    """The worker opens with its compact handshake, then sends bare heartbeats; a host disconnect ends serving."""
    reader, writer = host_streams
    serving = asyncio.create_task(worker_session.serve())
    (handshake_length,) = struct.unpack(">I", await reader.readexactly(4))
    handshake = await reader.readexactly(handshake_length)
    await send_to_worker(build_handshake_result(heartbeat_interval_seconds=0.01))

    (heartbeat_length,) = struct.unpack(">I", await reader.readexactly(4))
    heartbeat = await reader.readexactly(heartbeat_length)
    writer.write_eof()

    assert await serving is None
    assert handshake.startswith(b'{"jsonrpc":"2.0","id":0,"method":"handshake","params":{"protocol_versions":[10],')
    assert heartbeat == b'{"jsonrpc":"2.0","method":"heartbeat"}'


@pytest.mark.usefixtures("served_session")
async def test_dispatch_runs_handler_through_callbacks(send_to_worker: Send, receive_from_worker: Receive):
    """A dispatch whose handler applies then reads a child is answered once the host answers both callbacks."""
    await send_to_worker(build_dispatch(7, "CREATE", "assembly", {"part_size": 3}))
    apply_request = await receive_from_worker()
    await send_to_worker({"jsonrpc": "2.0", "id": apply_request.id, "result": None})
    read_request = await receive_from_worker()
    child = {"lifecycle_state": "ready", "config": {"size": 3}, "outputs": {"size": 4}}
    await send_to_worker({"jsonrpc": "2.0", "id": read_request.id, "result": {"resource": child}})

    response = await receive_from_worker()

    assert (apply_request.method, apply_request.params) == (
        "apply_resource",
        {
            "dispatch_id": 7,
            "child": {
                "provider": "acme/parts",
                "resource": "part",
                "name": "frame-part",
                "config": {"size": 3},
                "tags": None,
            },
        },
    )
    assert (read_request.method, read_request.params) == (
        "read_resource",
        {"dispatch_id": 7, "provider": "acme/parts", "resource": "part", "name": "frame-part"},
    )
    assert (response.id, response.result) == (7, {"outputs": {"part_size": 4}, "children_pending": False})


@pytest.mark.usefixtures("served_session")
async def test_request_with_invalid_params_is_refused(send_to_worker: Send, receive_from_worker: Receive):
    """A request whose params do not match its method is answered with the invalid-params code."""
    await send_to_worker(build_request(7, "dispatch", {"event_type": "create"}))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.id, response.error.code) == (7, INVALID_PARAMS_CODE)


@pytest.mark.usefixtures("served_session")
async def test_request_for_unserved_method_is_refused(send_to_worker: Send, receive_from_worker: Receive):
    """A request for a method the worker does not serve is answered with the method-not-found code."""
    await send_to_worker(build_request(7, "ping", None))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.error.code, response.error.message) == (METHOD_NOT_FOUND_CODE, "Method 'ping' is not served.")


@pytest.mark.usefixtures("served_session")
async def test_update_refused_as_existing_is_internal_error(send_to_worker: Send, receive_from_worker: Receive):
    """An AlreadyExistsError raised from on_update is a plain internal-error failure."""
    await send_to_worker(build_dispatch(7, "UPDATE", "claim", {"holder": "shop"}))

    response = await receive_from_worker()

    assert response.error is not None
    assert response.error.code == INTERNAL_ERROR_CODE


@pytest.mark.usefixtures("served_session")
async def test_create_refused_inside_group_is_answered_already_exists(
    send_to_worker: Send, receive_from_worker: Receive
):
    """An AlreadyExistsError inside an exception group from on_create is answered with the already-exists code."""
    await send_to_worker(build_dispatch(7, "CREATE", "claim", {"holder": "shop"}))

    response = await receive_from_worker()

    assert response.error is not None
    assert response.error.code == ALREADY_EXISTS_CODE


@pytest.mark.usefixtures("served_session")
async def test_handler_exiting_is_internal_error(send_to_worker: Send, receive_from_worker: Receive):
    """A handler calling sys.exit() is answered with an internal error saying so."""
    await send_to_worker(build_dispatch(7, "DELETE", "claim", {"holder": "shop"}))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.error.code, response.error.message) == (INTERNAL_ERROR_CODE, HANDLER_EXITED_MESSAGE)


@pytest.mark.usefixtures("served_session")
async def test_following_logs_unsupported_is_refused(send_to_worker: Send, receive_from_worker: Receive):
    """Following the logs of a type that cannot follow them is refused before any event is sent."""
    await send_to_worker(build_query(7, "resource_logs_follow", "claim", {"holder": "shop"}))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.id, response.error.code) == (7, FOLLOW_LOGS_UNSUPPORTED_CODE)


@pytest.mark.usefixtures("served_session")
async def test_following_logs_streams_encodable_entries(send_to_worker: Send, receive_from_worker: Receive):
    """Following logs sends a started event, each entry that can be encoded, then answers an empty result."""
    await send_to_worker(build_query(7, "resource_logs_follow", "part", {"size": 3}))

    frames = [await receive_from_worker() for _ in range(4)]

    assert [(frame.method, (frame.params or {}).get("event", {}).get("kind")) for frame in frames[:3]] == [
        ("resource_logs_follow_event", "started"),
        ("resource_logs_follow_event", "entry"),
        ("resource_logs_follow_event", "entry"),
    ]
    assert [frame.params["event"]["entry"]["message"] for frame in frames[1:3] if frame.params] == ["first", "second"]
    assert (frames[3].id, frames[3].result) == (7, {})


@pytest.mark.usefixtures("served_session")
async def test_result_with_non_finite_number_is_internal_error(send_to_worker: Send, receive_from_worker: Receive):
    """A result holding a number JSON cannot encode is answered with an internal error saying so."""
    await send_to_worker(build_query(7, "resource_vitals", "part", {"size": 3}))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.error.code, response.error.message) == (INTERNAL_ERROR_CODE, RESULT_NOT_SERIALIZABLE_MESSAGE)


@pytest.mark.usefixtures("served_session")
async def test_result_without_json_form_is_internal_error(send_to_worker: Send, receive_from_worker: Receive):
    """A result holding a value with no JSON form is answered with an internal error saying so."""
    await send_to_worker(build_query(7, "resource_logs", "claim", {"holder": "shop"}))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.error.code, response.error.message) == (INTERNAL_ERROR_CODE, RESULT_NOT_SERIALIZABLE_MESSAGE)


@pytest.mark.usefixtures("served_session")
async def test_result_over_maximum_frame_is_internal_error(send_to_worker: Send, receive_from_worker: Receive):
    """A result too large for one frame is not written; the request is answered with an internal error saying so."""
    await send_to_worker(build_query(7, "resource_logs", "part", {"size": 3}, tail=MAXIMUM_FRAME_BYTES // 2))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.error.code, response.error.message) == (INTERNAL_ERROR_CODE, RESULT_TOO_LARGE_MESSAGE)


@pytest.mark.usefixtures("served_session")
async def test_cancel_during_callback_is_answered_cancelled(send_to_worker: Send, receive_from_worker: Receive):
    """A cancel landing while the handler awaits a callback is answered with the cancelled code."""
    await send_to_worker(build_dispatch(7, "CREATE", "assembly", {"part_size": 3}))
    await receive_from_worker()
    await send_to_worker(build_cancel(7))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.id, response.error.code, response.error.message) == (
        7,
        CANCELLED_CODE,
        REQUEST_CANCELLED_MESSAGE,
    )


@pytest.mark.usefixtures("served_session")
async def test_cancel_before_start_skips_handler(send_to_worker: Send, receive_from_worker: Receive):
    """A request cancelled before it starts skips its handler and is answered cancelled; a second cancel is ignored."""
    await send_to_worker(build_dispatch(7, "CREATE", "assembly", {"part_size": 3}), build_cancel(7), build_cancel(7))

    response = await receive_from_worker()
    await send_to_worker(build_probe())
    probe_response = await receive_from_worker()

    assert response.error is not None
    assert (response.id, response.error.code, probe_response.id) == (7, CANCELLED_CODE, PROBE_CORRELATION_ID)


@pytest.mark.usefixtures("served_session")
async def test_cancel_swallowed_by_handler_is_answered_cancelled(send_to_worker: Send, receive_from_worker: Receive):
    """A handler that swallows the cancellation and returns has its result dropped and is answered cancelled."""
    await send_to_worker(build_dispatch(7, "UPDATE", "assembly", {"part_size": 3}))
    await receive_from_worker()
    await send_to_worker(build_cancel(7))

    response = await receive_from_worker()

    assert response.error is not None
    assert (response.id, response.error.code) == (7, CANCELLED_CODE)


@pytest.mark.usefixtures("served_session")
async def test_cancel_while_response_is_written_is_ignored(send_to_worker: Send, host_streams: Streams):
    """A cancel landing while the response is being written is ignored; the response arrives whole, unescaped UTF-8."""
    reader, _ = host_streams
    tail = 4 * 1024 * 1024
    await send_to_worker(build_query(7, "resource_logs", "part", {"size": 3}, tail=tail))
    (length,) = struct.unpack(">I", await reader.readexactly(4))
    await send_to_worker(build_cancel(7))

    body = await reader.readexactly(length)

    assert (json.loads(body)["id"], body.count("é".encode())) == (7, tail)


@pytest.mark.usefixtures("served_session")
async def test_cancel_for_unknown_request_is_ignored(send_to_worker: Send, receive_from_worker: Receive):
    """A cancel naming no running request is ignored: the next frame written answers the request after it."""
    await send_to_worker(build_cancel(7), build_probe())

    assert (await receive_from_worker()).id == PROBE_CORRELATION_ID


@pytest.mark.usefixtures("served_session")
async def test_cancel_with_invalid_params_is_ignored(send_to_worker: Send, receive_from_worker: Receive):
    """A cancel whose params name no correlation id is ignored: the next frame written answers the request after it."""
    await send_to_worker(build_cancel("seven"), build_probe())

    assert (await receive_from_worker()).id == PROBE_CORRELATION_ID


@pytest.mark.usefixtures("served_session")
async def test_unsolicited_response_is_ignored(send_to_worker: Send, receive_from_worker: Receive):
    """A response to no pending callback is ignored: the next frame written answers the request after it."""
    await send_to_worker({"jsonrpc": "2.0", "id": 42, "result": {}}, build_probe())

    assert (await receive_from_worker()).id == PROBE_CORRELATION_ID


@pytest.mark.usefixtures("served_session")
async def test_notification_other_than_cancel_is_ignored(send_to_worker: Send, receive_from_worker: Receive):
    """A notification other than cancel is ignored: the next frame written answers the request after it."""
    await send_to_worker({"jsonrpc": "2.0", "method": "ping"}, build_probe())

    assert (await receive_from_worker()).id == PROBE_CORRELATION_ID


async def test_shutdown_cancels_running_request_unanswered(
    send_to_worker: Send, receive_from_worker: Receive, shut_down: Callable[[], Awaitable[list[Any]]]
):
    """Shutdown cancels a request still awaiting a callback and leaves it unanswered."""
    await send_to_worker(build_dispatch(7, "CREATE", "assembly", {"part_size": 3}))
    await receive_from_worker()

    assert 7 not in [frame.get("id") for frame in await shut_down()]


async def test_malformed_frame_ends_serving(served_session: asyncio.Task[None], send_to_worker: Send):
    """A frame that is not a JSON-RPC message ends serving with a malformed-frame error."""
    await send_to_worker(["not", "a", "message"])

    with pytest.raises(MalformedFrameError):
        await served_session
