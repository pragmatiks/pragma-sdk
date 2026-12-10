"""Unit tests of the worker command line."""

import pytest

from pragma_sdk.worker.__main__ import parse_socket_descriptor


def test_socket_descriptor_number_is_parsed():
    """The number ``--socket-descriptor`` names is the descriptor the worker takes over."""
    assert parse_socket_descriptor(["--socket-descriptor", "7"]) == 7


def test_standard_stream_descriptor_exits_with_usage(capsys: pytest.CaptureFixture[str]):
    """A descriptor a standard stream holds exits with status 2 and says why on stderr."""
    with pytest.raises(SystemExit) as exit_info:
        parse_socket_descriptor(["--socket-descriptor", "2"])

    assert exit_info.value.code == 2
    assert "--socket-descriptor must name a descriptor of 3 or more, not 2, which a standard stream holds." in (
        capsys.readouterr().err
    )
