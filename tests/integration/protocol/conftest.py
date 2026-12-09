"""Fixtures of the protocol integration tests: asyncio streams over a connected Unix socket pair."""

import asyncio
import socket
from collections.abc import AsyncIterator

import pytest


@pytest.fixture
async def connected_streams() -> AsyncIterator[tuple[asyncio.StreamWriter, asyncio.StreamReader]]:
    """Provide the stream writer of one end of a connected Unix socket pair and the stream reader of the other.

    Yields:
        The writing end's stream writer and the reading end's stream reader;
        both ends are closed after the test.
    """
    writing_socket, reading_socket = socket.socketpair()
    _, writer = await asyncio.open_unix_connection(sock=writing_socket)
    reader, peer_writer = await asyncio.open_unix_connection(sock=reading_socket)

    yield writer, reader

    for stream_writer in (writer, peer_writer):
        stream_writer.close()
        await stream_writer.wait_closed()
