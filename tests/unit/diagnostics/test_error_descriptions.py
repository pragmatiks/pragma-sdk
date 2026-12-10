"""Unit tests of the error messages and traces that reveal no secret value."""

import re

import pytest
from pydantic import ValidationError, create_model

from pragma_sdk.diagnostics.error_descriptions import build_error_message, build_error_trace, format_exception_trace


def refuse_text(error: BaseException) -> str:
    """Refuse to describe an error as text.

    Args:
        error: The error being described.

    Raises:
        RuntimeError: Always.
    """
    raise RuntimeError("no text")


UnprintableError = type("UnprintableError", (Exception,), {"__str__": refuse_text})

Listener = create_model("Listener", port=(int, ...))


def raise_lookup_failure(*keys: str) -> None:
    """Raise a lookup failure.

    Args:
        *keys: The keys the failure names; none for a failure carrying no text.

    Raises:
        KeyError: Always.
    """
    raise KeyError(*keys)


def raise_caused_error() -> None:
    """Raise a connection error caused by a lookup failure carrying no text.

    Raises:
        ConnectionError: Always, caused by an empty ``KeyError``.
    """
    try:
        raise_lookup_failure()
    except KeyError as error:
        raise ConnectionError("Refused by https://database.test/orders?attempt=2") from error


def raise_replacing_error() -> None:
    """Raise a connection error that hides the lookup failure it replaces.

    Raises:
        ConnectionError: Always, suppressing its ``KeyError`` context.
    """
    try:
        raise_lookup_failure("orders")
    except KeyError:
        raise ConnectionError("Refused") from None


def location_pattern(function_name: str) -> str:
    """Build the pattern of a traceback location in this file.

    Args:
        function_name: The function the location points into.

    Returns:
        A pattern matching ``"<this file>:<line> in <function_name>"``.
    """
    return f"{re.escape(__file__)}:\\d+ in {function_name}"


def test_validation_error_message_names_failures():
    """A validation error is described by its model and failing locations."""
    error_info = pytest.raises(ValidationError, Listener.model_validate, 42)

    assert build_error_message(error_info.value) == (
        "Invalid Listener: (root): Input should be a valid dictionary or instance of Listener"
    )


def test_unprintable_error_is_named_by_type():
    """An error whose text cannot be built is described by its type name."""
    assert build_error_message(UnprintableError()) == "UnprintableError"


def test_error_trace_follows_explicit_cause():
    """A trace lists an error, then its cause, each with a redacted message and its locations."""
    error_info = pytest.raises(ConnectionError, raise_caused_error)

    trace = build_error_trace(error_info.value)

    assert [(entry["type"], entry["message"]) for entry in trace] == [
        ("ConnectionError", "Refused by https://database.test/orders?<redacted>"),
        ("KeyError", "KeyError"),
    ]
    assert re.fullmatch(location_pattern("raise_caused_error"), trace[0]["locations"][-1])
    assert re.fullmatch(location_pattern("raise_lookup_failure"), trace[1]["locations"][-1])


def test_error_trace_stops_at_suppressed_context():
    """A trace ends at an error raised ``from None``, hiding the error it replaced."""
    error_info = pytest.raises(ConnectionError, raise_replacing_error)

    assert [entry["type"] for entry in build_error_trace(error_info.value)] == ["ConnectionError"]


def test_error_trace_describes_group_members():
    """An exception group's entry carries one trace per member."""
    group = ExceptionGroup("Several refusals", [ValueError("first"), TypeError("second")])

    assert build_error_trace(group) == [
        {
            "type": "ExceptionGroup",
            "message": "Several refusals (2 sub-exceptions)",
            "locations": [],
            "exceptions": [
                [{"type": "ValueError", "message": "first", "locations": []}],
                [{"type": "TypeError", "message": "second", "locations": []}],
            ],
        }
    ]


def test_handled_exception_is_traced():
    """An ``exc_info`` of ``True`` traces the exception being handled."""
    try:
        raise_lookup_failure("orders")
    except KeyError:
        event = format_exception_trace(None, "error", {"event": "Lookup failed", "exc_info": True})

    assert "exc_info" not in event
    assert [entry["type"] for entry in event["exception"]] == ["KeyError"]


def test_logged_exception_is_traced():
    """An ``exc_info`` naming an exception is replaced by its trace."""
    event = format_exception_trace(None, "error", {"event": "Lookup failed", "exc_info": KeyError("orders")})

    assert event == {
        "event": "Lookup failed",
        "exception": [{"type": "KeyError", "message": "'orders'", "locations": []}],
    }


def test_logged_exception_tuple_is_traced():
    """An ``exc_info`` tuple is replaced by the trace of its exception."""
    error = KeyError("orders")

    event = format_exception_trace(None, "error", {"event": "Lookup failed", "exc_info": (KeyError, error, None)})

    assert event == {
        "event": "Lookup failed",
        "exception": [{"type": "KeyError", "message": "'orders'", "locations": []}],
    }


def test_event_without_exception_is_kept():
    """An event whose ``exc_info`` names no exception carries no trace."""
    assert format_exception_trace(None, "info", {"event": "Started", "exc_info": False}) == {"event": "Started"}
