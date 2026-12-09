"""Unit tests of the length-prefixed JSON-RPC framing of the worker protocol."""

import asyncio
import struct
from datetime import UTC, datetime

import pytest
from pydantic import Secret, SecretBytes, SecretStr

from pragma_sdk.protocol.codec import (
    ConnectionClosedError,
    FrameError,
    FrameTooLargeError,
    JsonRpcCodec,
    MalformedFrameError,
    build_revealed_payload,
)
from pragma_sdk.protocol.constants import MAXIMUM_FRAME_BYTES
from pragma_sdk.protocol.frames import (
    ChildResourcePayload,
    Envelope,
    ErrorObject,
    FailureFrame,
    NotificationFrame,
    ObserveResult,
    RequestFrame,
    SuccessFrame,
    UnsupportedProtocolData,
)
from pragma_sdk.types import EventType


def build_length_prefixed_frame(body: bytes) -> bytes:
    """Prefix a frame body with its 4-byte big-endian length.

    Args:
        body: The frame body.

    Returns:
        The length prefix followed by the body.
    """
    return struct.pack(">I", len(body)) + body


def build_ended_reader(data: bytes) -> asyncio.StreamReader:
    """Build a stream reader holding the given bytes, then the end of the stream.

    Args:
        data: Bytes the reader holds before its end.

    Returns:
        The stream reader.
    """
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()

    return reader


def test_secrets_are_revealed_at_every_depth():
    """Every Secret, SecretStr and SecretBytes value in a model, its mappings and its sequences is revealed."""
    child = ChildResourcePayload(
        provider="fubar/postgresql",
        resource="database",
        name="orders",
        config={
            "password": SecretStr("hunter2"),
            "certificate": SecretBytes(b"pem"),
            "port": Secret[int](5432),
            "replicas": ({"token": SecretStr("replica-token")},),
            "zones": frozenset({"eu-west-1"}),
        },
    )

    assert build_revealed_payload(child) == {
        "provider": "fubar/postgresql",
        "resource": "database",
        "name": "orders",
        "config": {
            "password": "hunter2",
            "certificate": b"pem",
            "port": 5432,
            "replicas": [{"token": "replica-token"}],
            "zones": ["eu-west-1"],
        },
        "tags": None,
    }


def test_request_carries_params_as_json_data():
    """A request's params are JSON data: datetimes as ISO text, enums as their values, bytes as UTF-8 text."""
    params = {"since": datetime(2026, 12, 9, tzinfo=UTC), "event_type": EventType.CREATE, "certificate": b"pem"}

    frame = JsonRpcCodec().build_request(7, "dispatch", params)

    assert frame == RequestFrame(
        jsonrpc="2.0",
        id=7,
        method="dispatch",
        params={"since": "2026-12-09T00:00:00Z", "event_type": "CREATE", "certificate": "pem"},
    )


def test_request_with_bytes_not_utf8_is_refused():
    """A request whose params hold bytes that are not UTF-8 is refused."""
    params = {"certificate": SecretBytes(b"\xff")}

    pytest.raises(UnicodeDecodeError, JsonRpcCodec().build_request, 1, "dispatch", params)


def test_notification_carries_revealed_params():
    """A notification's params cross with every secret value revealed."""
    params = {"correlation_id": 3, "token": SecretStr("hunter2")}

    frame = JsonRpcCodec().build_notification("resource_logs_follow_event", params)

    assert frame == NotificationFrame(
        jsonrpc="2.0", method="resource_logs_follow_event", params={"correlation_id": 3, "token": "hunter2"}
    )


def test_success_carries_result_model_as_plain_data():
    """A success response carries its result model as plain JSON data under the request's id."""
    frame = JsonRpcCodec().build_success(2, ObserveResult(outputs={"url": SecretStr("postgres://orders")}))

    assert frame == SuccessFrame(jsonrpc="2.0", id=2, result={"outputs": {"url": "postgres://orders"}})


def test_failure_escapes_characters_utf8_cannot_encode():
    """A failure's message writes characters UTF-8 cannot encode, such as a lone surrogate, as backslash escapes."""
    frame = JsonRpcCodec().build_failure(
        5, -32001, "Protocol \udcff refused", UnsupportedProtocolData(protocol_version=10)
    )

    assert frame == FailureFrame(
        jsonrpc="2.0",
        id=5,
        error=ErrorObject(code=-32001, message="Protocol \\udcff refused", data={"protocol_version": 10}),
    )


async def test_frame_is_read_as_unvalidated_envelope():
    """A frame is read into an envelope whose result is left unvalidated."""
    reader = build_ended_reader(build_length_prefixed_frame(b'{"jsonrpc":"2.0","id":4,"result":{"outputs":null}}'))

    envelope = await JsonRpcCodec().read(reader)

    assert envelope == Envelope(jsonrpc="2.0", id=4, result={"outputs": None})


async def test_close_between_frames_is_clean_close():
    """A peer closing before the next frame begins is a clean close."""
    with pytest.raises(ConnectionClosedError, match="^Connection closed$"):
        await JsonRpcCodec().read(build_ended_reader(b""))


async def test_close_inside_frame_header_is_no_clean_close():
    """A peer closing partway through a frame header fails the read without being a clean close."""
    with pytest.raises(FrameError, match="^Connection closed while reading frame header$") as error_info:
        await JsonRpcCodec().read(build_ended_reader(b"\x00\x00"))

    assert error_info.type is FrameError


async def test_announced_length_over_maximum_is_refused():
    """A header announcing a body over MAXIMUM_FRAME_BYTES is refused before any body is read."""
    reader = build_ended_reader(struct.pack(">I", MAXIMUM_FRAME_BYTES + 1))
    message = f"Frame length {MAXIMUM_FRAME_BYTES + 1} exceeds maximum {MAXIMUM_FRAME_BYTES}"

    with pytest.raises(FrameTooLargeError, match=f"^{message}$") as error_info:
        await JsonRpcCodec().read(reader)

    assert error_info.value.length == MAXIMUM_FRAME_BYTES + 1


async def test_close_inside_frame_body_is_no_clean_close():
    """A peer closing partway through a frame body fails the read without being a clean close."""
    reader = build_ended_reader(struct.pack(">I", 10) + b'{"json')

    with pytest.raises(FrameError, match="^Connection closed while reading frame body$") as error_info:
        await JsonRpcCodec().read(reader)

    assert error_info.type is FrameError


async def test_malformed_body_is_refused_without_repeating_it():
    """A body that is not a JSON-RPC message is refused with a message that never repeats the body's values."""
    codec = JsonRpcCodec()
    request_body = b'{"jsonrpc":"2.0","id":"hunter2"}'
    response_body = b'{"jsonrpc":"2.0","id":1,"error":{"code":"hunter2","message":"refused"}}'

    with pytest.raises(MalformedFrameError, match="^Malformed frame body: ") as request_error_info:
        await codec.read(build_ended_reader(build_length_prefixed_frame(request_body)))

    with pytest.raises(MalformedFrameError, match="^Malformed frame body: ") as response_error_info:
        await codec.read(build_ended_reader(build_length_prefixed_frame(response_body)))

    assert "hunter2" not in str(request_error_info.value)
    assert "hunter2" not in str(response_error_info.value)
