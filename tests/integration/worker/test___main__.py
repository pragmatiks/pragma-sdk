"""Integration tests of the worker taking over the host socket it inherits."""

import errno
import os
import socket

import pytest

from pragma_sdk.worker.__main__ import SocketDescriptorError, adopt_host_socket


def test_unopened_descriptor_is_refused():
    """A descriptor that is not open is refused as not open."""
    read_end, write_end = os.pipe()
    os.close(read_end)
    os.close(write_end)

    with pytest.raises(SocketDescriptorError) as error_info:
        adopt_host_socket(read_end)

    assert error_info.value.reason == "not_open"


def test_pipe_descriptor_is_refused():
    """A descriptor holding something other than a socket is refused as the wrong socket kind."""
    read_end, write_end = os.pipe()

    try:
        with pytest.raises(SocketDescriptorError) as error_info:
            adopt_host_socket(read_end)
    finally:
        os.close(read_end)
        os.close(write_end)

    assert error_info.value.reason == "wrong_socket_kind"
    assert error_info.value.fields == {"errno": errno.ENOTSOCK}


def test_datagram_socket_is_refused():
    """A Unix datagram socket is refused as the wrong socket kind, naming its family and type."""
    worker_end, host_end = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)

    with host_end, pytest.raises(SocketDescriptorError) as error_info:
        adopt_host_socket(worker_end.detach())

    assert error_info.value.reason == "wrong_socket_kind"
    assert error_info.value.fields == {"family": socket.AF_UNIX, "socket_type": socket.SOCK_DGRAM}


def test_unconnected_socket_is_refused():
    """A Unix stream socket connected to no peer is refused as not connected."""
    unconnected = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)

    with pytest.raises(SocketDescriptorError) as error_info:
        adopt_host_socket(unconnected.detach())

    assert error_info.value.reason == "not_connected"


def test_connected_socket_is_adopted_non_inheritable():
    """A connected Unix stream socket is taken over, reaching the host's end, and no longer inheritable."""
    worker_end, host_end = socket.socketpair()
    worker_end.set_inheritable(True)

    with host_end, adopt_host_socket(worker_end.detach()) as adopted:
        adopted.sendall(b"ping")

        assert host_end.recv(4) == b"ping"
        assert not adopted.get_inheritable()
