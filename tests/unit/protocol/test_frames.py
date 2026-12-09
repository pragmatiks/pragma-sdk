"""Unit tests of the frame models and payloads of the worker protocol."""

import re

import pytest
from pydantic import ValidationError

from pragma_sdk.protocol.frames import (
    CHILDREN_PENDING_WITH_OUTPUTS_MESSAGE,
    DispatchResult,
    Envelope,
    FrameKind,
    NotificationFrame,
)


def test_bare_notification_serializes_without_params():
    """A notification without params serializes without a params member."""
    frame = NotificationFrame(jsonrpc="2.0", method="heartbeat")

    assert frame.model_dump() == {"jsonrpc": "2.0", "method": "heartbeat"}


def test_notification_with_params_serializes_them():
    """A notification serializes params that are not None, empty ones included."""
    frame = NotificationFrame(jsonrpc="2.0", method="cancel", params={"correlation_id": 3})
    empty_frame = NotificationFrame(jsonrpc="2.0", method="cancel", params={})

    assert frame.model_dump() == {"jsonrpc": "2.0", "method": "cancel", "params": {"correlation_id": 3}}
    assert empty_frame.model_dump() == {"jsonrpc": "2.0", "method": "cancel", "params": {}}


def test_frame_without_id_is_notification():
    """A frame without an id is a notification."""
    assert Envelope(jsonrpc="2.0", method="heartbeat").kind is FrameKind.NOTIFICATION


def test_frame_with_id_without_method_is_response():
    """A frame with an id but no method is a response."""
    assert Envelope(jsonrpc="2.0", id=4, result={"outputs": None}).kind is FrameKind.RESPONSE


def test_frame_carrying_id_with_method_is_request():
    """A frame carrying both an id and a method is a request."""
    assert Envelope(jsonrpc="2.0", id=4, method="dispatch", params={}).kind is FrameKind.REQUEST


def test_dispatch_result_waiting_for_children_with_outputs_is_refused():
    """A dispatch result that waits for its children while carrying outputs is refused."""
    with pytest.raises(ValidationError, match=re.escape(CHILDREN_PENDING_WITH_OUTPUTS_MESSAGE)):
        DispatchResult(outputs={"url": "postgres://orders"}, children_pending=True)


def test_dispatch_result_with_either_answer_alone_is_accepted():
    """A dispatch result waiting for its children without outputs, like one carrying outputs alone, is accepted."""
    waiting = DispatchResult(outputs=None, children_pending=True)
    finished = DispatchResult(outputs={"url": "postgres://orders"})

    assert waiting.children_pending is True
    assert finished.children_pending is False
