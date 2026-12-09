"""Integration tests of writing length-prefixed JSON-RPC frames to a real Unix socket pair."""

import asyncio
import re
import struct

import pytest

from pragma_sdk.protocol.codec import FrameTooLargeError, JsonRpcCodec
from pragma_sdk.protocol.constants import MAXIMUM_FRAME_BYTES
from pragma_sdk.protocol.frames import ErrorObject, FailureFrame, RequestFrame, SuccessFrame


type ConnectedStreams = tuple[asyncio.StreamWriter, asyncio.StreamReader]
"""The ``connected_streams`` fixture's writer of one socket end and reader of the other."""


async def test_frame_is_written_as_length_prefix_before_compact_body(connected_streams: ConnectedStreams):
    """A frame goes out as a 4-byte big-endian length prefix, then its compact UTF-8 JSON body with text unescaped."""
    writer, reader = connected_streams
    body = '{"jsonrpc":"2.0","id":2,"result":{"name":"café"}}'.encode()

    await JsonRpcCodec().write(writer, SuccessFrame(jsonrpc="2.0", id=2, result={"name": "café"}))

    assert await reader.readexactly(4 + len(body)) == struct.pack(">I", len(body)) + body


async def test_frame_over_maximum_is_refused_before_writing(connected_streams: ConnectedStreams):
    """A frame whose body exceeds MAXIMUM_FRAME_BYTES is refused before any byte is written."""
    writer, reader = connected_streams
    frame = RequestFrame(jsonrpc="2.0", id=1, method="dispatch", params="x" * MAXIMUM_FRAME_BYTES)
    body_length = MAXIMUM_FRAME_BYTES + len('{"jsonrpc":"2.0","id":1,"method":"dispatch","params":""}')

    with pytest.raises(FrameTooLargeError, match=f"^Frame length {body_length} exceeds") as error_info:
        await JsonRpcCodec().write(writer, frame)

    writer.write_eof()

    assert error_info.value.length == body_length
    assert await reader.read() == b""


async def test_frame_with_non_finite_number_is_refused(connected_streams: ConnectedStreams):
    """A frame holding a NaN number is refused before any byte is written."""
    writer, reader = connected_streams
    error = ErrorObject(code=-32603, message="Observe failed", data={"ratio": float("nan")})

    with pytest.raises(ValueError, match=re.escape("Out of range float values are not JSON compliant")):
        await JsonRpcCodec().write(writer, FailureFrame(jsonrpc="2.0", id=3, error=error))

    writer.write_eof()

    assert await reader.read() == b""
