"""Fixtures of the worker integration tests: a provider served by a worker session over a connected socket pair.

The served provider comes first: its constants, resource classes, lifecycle methods and package loader.
The frame and stream helpers follow, then the fixtures, from the socket pair to the served session.
"""

import asyncio
import json
import math
import socket
import struct
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import suppress
from datetime import UTC, datetime
from functools import partial
from typing import Any

import pytest

from pragma_sdk.declaration.provider import DeclaredProvider
from pragma_sdk.exceptions import AlreadyExistsError
from pragma_sdk.models import Config, Field, Outputs, Resource
from pragma_sdk.protocol.codec import JsonRpcCodec
from pragma_sdk.protocol.constants import PROTOCOL_VERSION, SHUTDOWN_METHOD
from pragma_sdk.protocol.frames import Envelope, EnvelopeError, HandshakeParams, HandshakeResult
from pragma_sdk.protocol.pending import PendingResponses
from pragma_sdk.types import LogEntry, Vitals
from pragma_sdk.worker.executor import RequestScopedExecutor
from pragma_sdk.worker.handlers import RequestHandlers
from pragma_sdk.worker.resource_builder import ResourceBuilder
from pragma_sdk.worker.runtime_context import RuntimeContextProxy
from pragma_sdk.worker.session import HandshakeError, WorkerSession


DISTRIBUTION = "acme-parts"
"""Distribution the served provider is installed as."""

CATALOG_NAME = "acme/parts"
"""Provider catalog name the host names for the distribution."""

PACKAGE = __name__
"""Package the served provider's resource classes are defined in."""

LOGGED_AT = datetime(2026, 1, 1, tzinfo=UTC)
"""Timestamp of every log entry the provider yields."""


PartConfig = type(
    "PartConfig",
    (Config,),
    {
        "__module__": __name__,
        "__doc__": "Configuration of a part.\n\nAttributes:\n    size: Size of the part.",
        "__annotations__": {"size": Field[int]},
    },
)

PartOutputs = type(
    "PartOutputs",
    (Outputs,),
    {
        "__module__": __name__,
        "__doc__": "Outputs of a part.\n\nAttributes:\n    size: Size the part was built at.",
        "__annotations__": {"size": int},
    },
)


async def build_part(part: Any) -> Outputs:
    """Build a part.

    Args:
        part: The part.

    Returns:
        The part's configured size.
    """
    return PartOutputs(size=part.config.size)


async def list_part_logs(part: Any, since: datetime | None = None, tail: int = 100) -> AsyncIterator[LogEntry]:
    """Yield one entry whose message repeats a non-ASCII character as many times as the requested tail.

    Args:
        part: The part.
        since: Ignored.
        tail: Length of the entry's message.

    Yields:
        One entry.
    """
    yield LogEntry(timestamp=LOGGED_AT, level="info", message="é" * tail)


async def follow_part_logs(part: Any, since: datetime | None = None, tail: int = 100) -> AsyncIterator[LogEntry]:
    """Yield an entry, one with a metadata value JSON cannot encode, then another entry.

    Args:
        part: The part.
        since: Ignored.
        tail: Ignored.

    Yields:
        Three entries.
    """
    yield LogEntry(timestamp=LOGGED_AT, level="info", message="first")
    yield LogEntry(timestamp=LOGGED_AT, level="warn", message="unencodable", metadata={"ratio": math.nan})
    yield LogEntry(timestamp=LOGGED_AT, level="info", message="second")


async def measure_part_vitals(part: Any) -> Vitals:
    """Report vitals carrying a detail JSON cannot encode.

    Args:
        part: The part.

    Returns:
        Nominal vitals whose ratio is not a number.
    """
    return Vitals(status="nominal", details={"ratio": math.nan})


PartResource = type(
    "PartResource",
    (Resource[PartConfig, PartOutputs],),
    {
        "__module__": __name__,
        "__doc__": "A part, built at its configured size.",
        "resource": "part",
        "on_create": build_part,
        "logs": list_part_logs,
        "follow_logs": follow_part_logs,
        "vitals": measure_part_vitals,
    },
)

ClaimConfig = type(
    "ClaimConfig",
    (Config,),
    {
        "__module__": __name__,
        "__doc__": "Configuration of a claim.\n\nAttributes:\n    holder: Who holds the claim.",
        "__annotations__": {"holder": Field[str]},
    },
)

ClaimOutputs = type(
    "ClaimOutputs",
    (Outputs,),
    {
        "__module__": __name__,
        "__doc__": "Outputs of a claim.\n\nAttributes:\n    holder: Who holds the claim.",
        "__annotations__": {"holder": str},
    },
)


async def create_taken_claim(claim: Any) -> Outputs:
    """Create a claim whose object another owner holds, failing with the refusal inside a group.

    Args:
        claim: The claim.

    Raises:
        ExceptionGroup: Always, holding an ``AlreadyExistsError``.
    """
    raise ExceptionGroup("create failed", [AlreadyExistsError("The claim is held by another owner.")])


async def update_taken_claim(claim: Any, previous_config: Any) -> Outputs:
    """Update a claim whose object another owner holds.

    Args:
        claim: The claim.
        previous_config: Ignored.

    Raises:
        AlreadyExistsError: Always.
    """
    raise AlreadyExistsError("The claim is held by another owner.")


async def exit_worker(claim: Any) -> None:
    """Exit the worker process instead of deleting a claim.

    Args:
        claim: The claim.
    """
    sys.exit(3)


async def list_unencodable_claim_logs(
    claim: Any, since: datetime | None = None, tail: int = 100
) -> AsyncIterator[LogEntry]:
    """Yield one entry whose metadata holds a value with no JSON form.

    Args:
        claim: The claim.
        since: Ignored.
        tail: Ignored.

    Yields:
        One entry.
    """
    yield LogEntry(timestamp=LOGGED_AT, level="info", message="claimed", metadata={"handle": object()})


ClaimResource = type(
    "ClaimResource",
    (Resource[ClaimConfig, ClaimOutputs],),
    {
        "__module__": __name__,
        "__doc__": "A claim on an object another owner holds, which cannot follow its logs.",
        "resource": "claim",
        "on_create": create_taken_claim,
        "on_update": update_taken_claim,
        "on_delete": exit_worker,
        "logs": list_unencodable_claim_logs,
    },
)

AssemblyConfig = type(
    "AssemblyConfig",
    (Config,),
    {
        "__module__": __name__,
        "__doc__": "Configuration of an assembly.\n\nAttributes:\n    part_size: Size of the assembly's part.",
        "__annotations__": {"part_size": Field[int]},
    },
)

AssemblyOutputs = type(
    "AssemblyOutputs",
    (Outputs,),
    {
        "__module__": __name__,
        "__doc__": "Outputs of an assembly.\n\nAttributes:\n    part_size: Size of the assembly's part.",
        "__annotations__": {"part_size": int},
    },
)


def build_assembly_part(assembly: Any) -> Any:
    """Build the part an assembly owns.

    Args:
        assembly: The assembly.

    Returns:
        The part, named after the assembly.
    """
    return PartResource(
        project_id=assembly.project_id,
        name=f"{assembly.name}-part",
        config=PartConfig.model_validate({"size": assembly.config.part_size}),
    )


async def build_assembly(assembly: Any) -> Outputs:
    """Apply an assembly's part, then read it back.

    Args:
        assembly: The assembly.

    Returns:
        The size of the part as read back.
    """
    part = build_assembly_part(assembly)
    await part.apply()
    read_part = await part.read()

    return AssemblyOutputs(part_size=read_part.outputs.size)


async def rebuild_assembly(assembly: Any, previous_config: Any) -> Outputs:
    """Read an assembly's part, swallowing a cancellation of the read.

    Args:
        assembly: The assembly.
        previous_config: Ignored.

    Returns:
        The assembly's configured part size.
    """
    with suppress(asyncio.CancelledError):
        await build_assembly_part(assembly).read()

    return AssemblyOutputs(part_size=assembly.config.part_size)


AssemblyResource = type(
    "AssemblyResource",
    (Resource[AssemblyConfig, AssemblyOutputs],),
    {
        "__module__": __name__,
        "__doc__": "An assembly owning one part; an update swallows a cancellation.",
        "resource": "assembly",
        "on_create": build_assembly,
        "on_update": rebuild_assembly,
    },
)

RESOURCE_TYPES: dict[str, type[Resource]] = {
    resource_class.resource: resource_class for resource_class in (PartResource, ClaimResource, AssemblyResource)
}
"""The served provider's resource classes, by resource type name."""


def derive_bound_package_catalog_names(distribution_catalog_names: dict[str, str]) -> dict[str, str]:
    """Bind the catalog name the host names for the served distribution to this module's package.

    Args:
        distribution_catalog_names: Catalog names keyed by normalized distribution name.

    Returns:
        The served distribution's catalog name, keyed by this module's package.
    """
    return {PACKAGE: distribution_catalog_names[DISTRIBUTION]}


def encode_frames(*messages: Any) -> bytes:
    """Encode JSON values as the length-prefixed frames the protocol carries.

    Args:
        *messages: The frame bodies, each any JSON value.

    Returns:
        The frames, each a big-endian length prefix before its compact JSON body.
    """
    bodies = [json.dumps(message, separators=(",", ":")).encode() for message in messages]

    return b"".join(struct.pack(">I", len(body)) + body for body in bodies)


def decode_frames(data: bytes) -> list[Any]:
    """Decode the length-prefixed frames a stream carried.

    Args:
        data: The frames, each a big-endian length prefix before its JSON body.

    Returns:
        The frame bodies, in stream order.
    """
    frames = []
    offset = 0

    while offset < len(data):
        (length,) = struct.unpack_from(">I", data, offset)
        frames.append(json.loads(data[offset + 4 : offset + 4 + length]))
        offset += 4 + length

    return frames


async def open_streams(connected_socket: socket.socket) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Open asyncio streams over one end of a socket pair.

    Args:
        connected_socket: The end of the socket pair.

    Returns:
        The end's stream reader and stream writer.
    """
    return await asyncio.open_unix_connection(sock=connected_socket)


async def close_writer(writer: asyncio.StreamWriter) -> None:
    """Close a stream writer, whether or not its peer already closed.

    Args:
        writer: The stream writer.
    """
    writer.close()

    with suppress(ConnectionError):
        await writer.wait_closed()


@pytest.fixture
def socket_pair() -> Iterator[tuple[socket.socket, socket.socket]]:
    """Provide a connected Unix socket pair.

    Yields:
        The worker's end and the host's end; both are closed after the test.
    """
    worker_socket, host_socket = socket.socketpair()

    yield worker_socket, host_socket

    worker_socket.close()
    host_socket.close()


@pytest.fixture
async def worker_streams(
    socket_pair: tuple[socket.socket, socket.socket],
) -> AsyncIterator[tuple[asyncio.StreamReader, asyncio.StreamWriter]]:
    """Provide the streams the worker session reads from and writes to.

    Args:
        socket_pair: The connected socket pair.

    Yields:
        The worker end's stream reader and stream writer; the writer is closed after the test.
    """
    reader, writer = await open_streams(socket_pair[0])

    yield reader, writer

    await close_writer(writer)


@pytest.fixture
async def host_streams(
    socket_pair: tuple[socket.socket, socket.socket],
) -> AsyncIterator[tuple[asyncio.StreamReader, asyncio.StreamWriter]]:
    """Provide the streams the test reads from and writes to as the host.

    Args:
        socket_pair: The connected socket pair.

    Yields:
        The host end's stream reader and stream writer; the writer is closed after the test.
    """
    reader, writer = await open_streams(socket_pair[1])

    yield reader, writer

    await close_writer(writer)


@pytest.fixture
def codec() -> JsonRpcCodec:
    """Provide the frame codec.

    Returns:
        The codec.
    """
    return JsonRpcCodec()


@pytest.fixture
def pending_responses() -> PendingResponses:
    """Provide the worker's table of callbacks awaiting the host's answer.

    Returns:
        An empty table.
    """
    return PendingResponses()


@pytest.fixture
def request_scoped_executor() -> Iterator[RequestScopedExecutor]:
    """Provide the worker's default executor, holding no work.

    Yields:
        The executor; it is shut down after the test.
    """
    executor = RequestScopedExecutor()

    yield executor

    executor.shutdown()


@pytest.fixture
def handshake_params() -> HandshakeParams:
    """Provide the handshake of a worker serving the part, claim and assembly resource types.

    Returns:
        The handshake parameters.
    """
    return DeclaredProvider(
        distribution=DISTRIBUTION,
        short_name="parts",
        package=PACKAGE,
        distribution_version="1.0.0",
        sdk_version="38.1.1",
        resource_types=RESOURCE_TYPES,
    ).build_handshake_params()


@pytest.fixture
def build_worker_session(
    worker_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter],
    handshake_params: HandshakeParams,
    codec: JsonRpcCodec,
    pending_responses: PendingResponses,
    request_scoped_executor: RequestScopedExecutor,
) -> Callable[[Callable[[dict[str, str]], dict[str, str]]], WorkerSession]:
    """Provide a builder of worker sessions serving the provider over the worker's streams.

    Args:
        worker_streams: The worker end's streams.
        handshake_params: The worker's handshake.
        codec: The frame codec.
        pending_responses: The worker's table of pending callbacks.
        request_scoped_executor: The worker's default executor.

    Returns:
        A function building a session from the loader of the package catalog names it binds.
    """
    reader, writer = worker_streams

    def build(loader: Callable[[dict[str, str]], dict[str, str]]) -> WorkerSession:
        """Build a worker session.

        Args:
            loader: Loads the catalog name of each cataloged distribution's package.

        Returns:
            The session, not yet serving.
        """
        return WorkerSession(
            reader=reader,
            writer=writer,
            handshake_params=handshake_params,
            codec=codec,
            request_handlers=RequestHandlers(RESOURCE_TYPES, ResourceBuilder()),
            pending_responses=pending_responses,
            runtime_context_factory=partial(
                RuntimeContextProxy, writer=writer, pending_responses=pending_responses, codec=codec
            ),
            package_catalog_names_loader=loader,
            executor=request_scoped_executor,
        )

    return build


@pytest.fixture
def worker_session(build_worker_session: Callable[..., WorkerSession]) -> WorkerSession:
    """Provide a worker session binding the served distribution's catalog name to this module's package.

    Args:
        build_worker_session: The session builder.

    Returns:
        The session, not yet serving.
    """
    return build_worker_session(derive_bound_package_catalog_names)


@pytest.fixture
def runtime_context_proxy(
    worker_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter],
    pending_responses: PendingResponses,
    codec: JsonRpcCodec,
) -> RuntimeContextProxy:
    """Provide the runtime context of dispatch 7, forwarding its callbacks over the worker's end.

    Args:
        worker_streams: The worker end's streams.
        pending_responses: The worker's table of pending callbacks.
        codec: The frame codec.

    Returns:
        The proxy.
    """
    _, writer = worker_streams

    return RuntimeContextProxy(7, writer, pending_responses, codec)


@pytest.fixture
def send_to_worker(
    host_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter],
) -> Callable[..., Awaitable[None]]:
    """Provide a writer of frames from the host to the worker.

    Args:
        host_streams: The host end's streams.

    Returns:
        A function writing JSON values as frames in one write, as ``await send(*messages)``.
    """
    _, writer = host_streams

    async def send(*messages: Any) -> None:
        """Write JSON values as frames in one write.

        Args:
            *messages: The frame bodies.
        """
        writer.write(encode_frames(*messages))
        await writer.drain()

    return send


@pytest.fixture
def receive_from_worker(
    host_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter], codec: JsonRpcCodec
) -> Callable[[], Awaitable[Envelope]]:
    """Provide a reader of the worker's next frame.

    Args:
        host_streams: The host end's streams.
        codec: The frame codec.

    Returns:
        A function reading the next frame the worker wrote.
    """
    reader, _ = host_streams

    return partial(codec.read, reader)


@pytest.fixture
def receive_error_from_worker(
    receive_from_worker: Callable[[], Awaitable[Envelope]],
) -> Callable[[int], Awaitable[EnvelopeError]]:
    """Provide a reader of the worker's next frame as the error answering a request.

    Args:
        receive_from_worker: The host's frame reader.

    Returns:
        A function reading the next frame the worker wrote, asserting that it
        answers the request with the given correlation id with an error, and
        returning the error, as ``await receive(correlation_id)``.
    """

    async def receive(correlation_id: int) -> EnvelopeError:
        """Read the worker's next frame as the error answering a request.

        Args:
            correlation_id: Correlation id of the request the frame answers.

        Returns:
            The frame's error.
        """
        response = await receive_from_worker()

        assert response.id == correlation_id
        assert response.error is not None

        return response.error

    return receive


@pytest.fixture
def answer_callback(
    receive_from_worker: Callable[[], Awaitable[Envelope]], pending_responses: PendingResponses
) -> Callable[[dict[str, Any]], Awaitable[Envelope]]:
    """Provide the host's answer to the next callback the worker sends, delivered as the session would deliver it.

    Args:
        receive_from_worker: The host's frame reader.
        pending_responses: The worker's table of pending callbacks.

    Returns:
        A function reading the next callback request and resolving it with
        a response holding the given ``result`` or ``error`` member, returning
        the request.
    """

    async def answer(member: dict[str, Any]) -> Envelope:
        """Read the next callback request and resolve it.

        Args:
            member: The response's ``result`` or ``error`` member.

        Returns:
            The callback request.
        """
        request = await receive_from_worker()
        response = Envelope.model_validate({"jsonrpc": "2.0", "id": request.id, **member})
        pending_responses.resolve(request.id or 0, response)

        return request

    return answer


@pytest.fixture
def fail_handshake(
    host_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter],
    send_to_worker: Callable[..., Awaitable[None]],
    receive_from_worker: Callable[[], Awaitable[Envelope]],
) -> Callable[..., Awaitable[HandshakeError]]:
    """Provide a runner of a session whose handshake the host answers with given frames, then a disconnect.

    Args:
        host_streams: The host end's streams.
        send_to_worker: The host's frame writer.
        receive_from_worker: The host's frame reader.

    Returns:
        A function serving a session until its handshake fails, as
        ``await fail(session, *answers)``, returning the handshake error.
    """
    _, writer = host_streams

    async def fail(session: WorkerSession, *answers: Any) -> HandshakeError:
        """Serve a session, answer its handshake with frames, then close the host's end for writing.

        Args:
            session: The session.
            *answers: The frame bodies answering the handshake.

        Returns:
            The error the handshake failed with.
        """
        serving = asyncio.create_task(session.serve())
        await receive_from_worker()
        await send_to_worker(*answers)
        writer.write_eof()

        with pytest.raises(HandshakeError) as caught:
            await serving

        return caught.value

    return fail


@pytest.fixture
async def served_session(
    worker_session: WorkerSession,
    codec: JsonRpcCodec,
    host_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter],
) -> AsyncIterator[asyncio.Task[None]]:
    """Provide a worker session serving requests after a handshake the host accepted with an hourly heartbeat.

    Args:
        worker_session: The session.
        codec: The frame codec.
        host_streams: The host end's streams.

    Yields:
        The task serving the session; after the test the host shuts it down
        unless it already ended, and it is awaited.
    """
    reader, writer = host_streams
    serving = asyncio.create_task(worker_session.serve())
    handshake = await codec.read(reader)
    result = HandshakeResult(
        protocol_version=PROTOCOL_VERSION,
        distribution_catalog_names={DISTRIBUTION: CATALOG_NAME},
        heartbeat_interval_seconds=3600,
    )
    await codec.write(writer, codec.build_success(handshake.id or 0, result))

    yield serving

    if not serving.done():
        await codec.write(writer, codec.build_request(0, SHUTDOWN_METHOD, None))
        await serving


@pytest.fixture
def shut_down(
    served_session: asyncio.Task[None],
    worker_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter],
    host_streams: tuple[asyncio.StreamReader, asyncio.StreamWriter],
    send_to_worker: Callable[..., Awaitable[None]],
) -> Callable[[], Awaitable[list[Any]]]:
    """Provide a shutdown of the served session that returns every frame the worker wrote and the host did not read.

    Args:
        served_session: The task serving the session.
        worker_streams: The worker end's streams.
        host_streams: The host end's streams.
        send_to_worker: The host's frame writer.

    Returns:
        A function sending ``shutdown``, awaiting the session's end, closing
        the worker's end and decoding what the host has left to read.
    """
    _, worker_writer = worker_streams
    host_reader, _ = host_streams

    async def shut() -> list[Any]:
        """Shut the session down and decode what the worker left unread.

        Returns:
            The frame bodies the host had not read when the worker's end closed.
        """
        await send_to_worker({"jsonrpc": "2.0", "id": 0, "method": SHUTDOWN_METHOD})
        await served_session
        await close_writer(worker_writer)

        return decode_frames(await host_reader.read())

    return shut
