"""Unit tests of the log processors that keep secret values out of log events."""

from pragma_sdk.diagnostics.structured_logging import redact_event_text


def test_event_text_is_redacted():
    """An event text loses URL credentials, URL queries and pydantic input values."""
    event = {
        "event": "Upload to https://alice:opensesame@storage.test/bucket?signature=xyz failed: "
        "input_value='orders', input_type=str",
        "level": "error",
    }

    assert redact_event_text(None, "error", event) == {
        "event": "Upload to https://<redacted>@storage.test/bucket?<redacted> failed: "
        "input_value=<redacted>, input_type=str",
        "level": "error",
    }


def test_event_without_text_is_kept():
    """An event whose ``event`` member is not text is kept as it is."""
    event = {"event": {"rows": 3}, "level": "info"}

    assert redact_event_text(None, "info", event) == {"event": {"rows": 3}, "level": "info"}
