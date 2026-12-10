"""Unit tests of the parser reading a followed log stream from server-sent events."""

import re
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime

import pytest

from pragma_sdk.client_log_follow import (
    LogFollowEnd,
    LogFollowEntry,
    LogFollowError,
    parse_log_follow_stream,
    parse_log_follow_stream_async,
)
from pragma_sdk.exceptions import LogFollowInterruptedError
from pragma_sdk.types import LogEntry


ENTRY_LINES = [
    "event: entry",
    'data: {"timestamp": "2026-12-10T09:30:00Z", "level": "info", "message": "Started"}',
    "",
]

ENDED_STREAM = [
    ": keep-alive",
    "id: 7",
    *ENTRY_LINES,
    "event: heartbeat",
    "data: {}",
    "",
    "",
    "event: end",
    'data: {"reason": "completed"}',
    "",
    *ENTRY_LINES,
]

ENDED_STREAM_EVENTS = [
    LogFollowEntry(
        entry=LogEntry(timestamp=datetime(2026, 12, 10, 9, 30, tzinfo=UTC), level="info", message="Started")
    ),
    LogFollowEnd(reason="completed"),
]

BROKEN_STREAM = ["event: error", 'data: {"message": "The log buffer overflowed.", "reason": "overflow"}']

BROKEN_STREAM_EVENTS = [LogFollowError(message="The log buffer overflowed.", reason="overflow")]

INTERRUPTED_MESSAGE = "^" + re.escape("The log stream closed before it ended. Follow again to continue.") + "$"


async def stream_lines(lines: Sequence[str]) -> AsyncIterator[str]:
    """Stream lines asynchronously.

    Args:
        lines: The lines to stream.

    Yields:
        Each line in turn.
    """
    for line in lines:
        yield line


def test_stream_yields_entries_until_end():
    """Entries are read up to the end event, skipping comments, ignored fields, unknown events and empty events."""
    assert list(parse_log_follow_stream(ENDED_STREAM)) == ENDED_STREAM_EVENTS


async def test_stream_yields_entries_until_end_async():
    """Entries are read up to the end event from async lines, skipping what carries no known event."""
    assert [event async for event in parse_log_follow_stream_async(stream_lines(ENDED_STREAM))] == ENDED_STREAM_EVENTS


def test_terminal_event_without_closing_blank_line_counts():
    """An error event the lines end on without its closing blank line is still read."""
    assert list(parse_log_follow_stream(BROKEN_STREAM)) == BROKEN_STREAM_EVENTS


async def test_terminal_event_without_closing_blank_line_counts_async():
    """An error event async lines end on without its closing blank line is still read."""
    assert [event async for event in parse_log_follow_stream_async(stream_lines(BROKEN_STREAM))] == BROKEN_STREAM_EVENTS


def test_stream_closing_before_terminal_event_is_interrupted():
    """Lines running out before an end or error event interrupt the stream."""
    pytest.raises(LogFollowInterruptedError, list, parse_log_follow_stream(ENTRY_LINES)).match(INTERRUPTED_MESSAGE)


async def test_stream_closing_before_terminal_event_is_interrupted_async():
    """Async lines running out before an end or error event interrupt the stream."""
    with pytest.raises(LogFollowInterruptedError, match=INTERRUPTED_MESSAGE):
        [event async for event in parse_log_follow_stream_async(stream_lines(ENTRY_LINES))]
