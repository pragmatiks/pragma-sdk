"""Unit tests of the pure decisions of a project file's upload."""

import functools
import io
import re
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from pragma_sdk.exceptions import FileUploadNotStoredError, FileUploadNotStoredReason, UploadError, UploadExpiredError
from pragma_sdk.file_upload import (
    FileUploadWaitStep,
    decide_file_upload_progress,
    declare_file_upload_when_free,
    declare_file_upload_when_free_async,
    open_upload_source,
    open_upload_source_async,
    parse_busy_retry_delay,
    parse_file_upload_outcome,
    read_content_md5,
    reporting_changed_source,
    wait_file_stored,
    wait_file_stored_async,
)
from pragma_sdk.models import DeclaredFileUpload, FileMetadata, FileUploadOutcome, FileUploadProgress, UploadOutcome


DECLARATION_REQUEST = httpx.Request("POST", "https://api.pragmatiks.test/projects/shop/files/report.pdf/upload")

UPLOAD_REQUEST = httpx.Request("PUT", "https://storage.test/files/report.pdf?signature=abc")

DECLARED_UPLOAD = DeclaredFileUpload(operation_id="operation-1")

STORED_FILE = FileMetadata(
    url="https://storage.test/files/report.pdf",
    public_url="https://files.pragmatiks.test/shop/report.pdf",
    size=6,
    content_type="application/pdf",
    checksum="6Y0vAB2lZ4s5SC7731dw3A==",
    uploaded_at=datetime(2026, 12, 10, tzinfo=UTC),
)

STORED_PROGRESS = FileUploadProgress(operation_id="operation-1", outcome=FileUploadOutcome.STORED, file=STORED_FILE)

FAILED_PROGRESS = FileUploadProgress(
    operation_id="operation-1", outcome=FileUploadOutcome.FAILED, error_message="The file could not be stored."
)


def build_busy_response(retry_after: str) -> httpx.Response:
    """Build the answer to a declaration while another upload of the name is being stored.

    Args:
        retry_after: The ``Retry-After`` header the answer carries.

    Returns:
        A ``409 file_upload_in_progress`` answer.
    """
    return httpx.Response(
        409,
        json={"detail": {"error": "file_upload_in_progress"}},
        headers={"Retry-After": retry_after},
        request=DECLARATION_REQUEST,
    )


def build_refusal(response: httpx.Response) -> httpx.HTTPStatusError:
    """Build the refusal of a declaration.

    Args:
        response: The answer refusing the declaration.

    Returns:
        The refusal.
    """
    return httpx.HTTPStatusError("Declaration refused", request=DECLARATION_REQUEST, response=response)


def refuse_declaration(response: httpx.Response) -> DeclaredFileUpload:
    """Refuse a declaration.

    Args:
        response: The answer refusing the declaration.

    Raises:
        httpx.HTTPStatusError: Always.
    """  # noqa: DOC502
    refusal = build_refusal(response)
    raise refusal


async def refuse_declaration_async(response: httpx.Response) -> DeclaredFileUpload:
    """Refuse a declaration, asynchronously.

    Args:
        response: The answer refusing the declaration.

    Raises:
        httpx.HTTPStatusError: Always.
    """  # noqa: DOC502
    refusal = build_refusal(response)
    raise refusal


def answer[Answer](value: Answer) -> Answer:
    """Answer a request.

    Args:
        value: The answer.

    Returns:
        The answer.
    """
    return value


async def answer_async[Answer](value: Answer) -> Answer:
    """Answer a request asynchronously.

    Args:
        value: The answer.

    Returns:
        The answer.
    """
    return value


def test_memory_source_holds_content():
    """Bytes held in memory are uploaded as they are, sized by their length."""
    with open_upload_source(b"report") as source:
        assert (source.file.read(), source.size) == (b"report", 6)


async def test_memory_source_holds_content_async():
    """Bytes held in memory are uploaded as they are, sized by their length, asynchronously."""
    async with open_upload_source_async(b"report") as source:
        assert (source.file.read(), source.size) == (b"report", 6)


def test_text_file_is_refused():
    """A file opened in text mode is refused."""
    text_file: Any = io.StringIO("report")
    message = "The file to upload must be opened for binary reading."

    with (
        pytest.raises(TypeError, match=f"^{re.escape(message)}$"),
        open_upload_source(text_file),
    ):
        pass


def test_content_md5_hashes_from_start():
    """The Content-MD5 hashes the file from its start, whatever its position."""
    file = io.BytesIO(b"report")
    file.seek(3)

    assert read_content_md5(file, 6) == "6Y0vAB2lZ4s5SC7731dw3A=="


def test_short_file_is_reported_changed():
    """A file ending before its size while it is hashed is reported as changed."""
    with pytest.raises(FileUploadNotStoredError) as error_info, reporting_changed_source("report.pdf", None):
        read_content_md5(io.BytesIO(b"rep"), 6)

    assert (error_info.value.reason, error_info.value.operation_id) == (FileUploadNotStoredReason.CHANGED, None)
    assert str(error_info.value.__cause__) == "The file ended 3 bytes before its declared size."


def test_stored_upload_is_parsed():
    """A 2xx from storage parses as stored."""
    response = httpx.Response(200, request=UPLOAD_REQUEST)

    assert parse_file_upload_outcome(response, "report.pdf", "operation-1") == UploadOutcome.STORED


@pytest.mark.parametrize(
    ("storage_error_code", "reason", "cause_type"),
    [
        pytest.param("ExpiredToken", FileUploadNotStoredReason.EXPIRED, UploadExpiredError, id="expired"),
        pytest.param("BadDigest", FileUploadNotStoredReason.CHANGED, UploadError, id="bad-digest"),
    ],
)
def test_refused_upload_is_reported_unstored(
    storage_error_code: str, reason: FileUploadNotStoredReason, cause_type: type[UploadError]
):
    """An expired address or bytes refused with ``BadDigest`` report the file unstored, storage's refusal its cause."""
    response = httpx.Response(400, content=f"<Error><Code>{storage_error_code}</Code></Error>", request=UPLOAD_REQUEST)

    error_info = pytest.raises(
        FileUploadNotStoredError, parse_file_upload_outcome, response, "report.pdf", "operation-1"
    )

    assert (error_info.value.reason, error_info.value.operation_id) == (reason, "operation-1")
    assert type(error_info.value.__cause__) is cause_type


def test_other_storage_refusal_is_raised():
    """Any other storage refusal is raised as storage's own refusal."""
    response = httpx.Response(403, content="<Error><Code>AccessDenied</Code></Error>", request=UPLOAD_REQUEST)

    error_info = pytest.raises(UploadError, parse_file_upload_outcome, response, "report.pdf", "operation-1")

    assert (error_info.value.status_code, error_info.value.storage_error_code) == (403, "AccessDenied")


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"busy", id="not-json"),
        pytest.param(b'{"detail": {"error": "file_too_large"}}', id="not-busy"),
    ],
)
def test_conflict_without_busy_detail_has_no_retry(content: bytes):
    """A 409 that does not report the name busy carries no retry delay."""
    assert parse_busy_retry_delay(build_refusal(httpx.Response(409, content=content))) is None


def test_busy_refusal_without_retry_after_waits_default():
    """A busy refusal without a usable ``Retry-After`` waits the default delay."""
    assert parse_busy_retry_delay(build_refusal(build_busy_response("soon"))) == 5.0


@pytest.mark.parametrize(
    ("progress", "expected"),
    [
        pytest.param(
            FileUploadProgress(operation_id="operation-2", outcome=FileUploadOutcome.STORED, file=STORED_FILE),
            FileUploadNotStoredReason.SUPERSEDED,
            id="superseded",
        ),
        pytest.param(
            FileUploadProgress(operation_id="operation-1", outcome=FileUploadOutcome.STORED),
            FileUploadNotStoredReason.DELETED,
            id="stored-without-file",
        ),
        pytest.param(
            FileUploadProgress(operation_id="operation-1", outcome=FileUploadOutcome.EXPIRED),
            FileUploadNotStoredReason.EXPIRED,
            id="expired",
        ),
        pytest.param(
            FileUploadProgress(operation_id="operation-1", outcome=FileUploadOutcome.PENDING, stored_bytes=2),
            FileUploadWaitStep.ADVANCED,
            id="first-read",
        ),
    ],
)
def test_upload_progress_is_decided(
    progress: FileUploadProgress, expected: FileUploadWaitStep | FileUploadNotStoredReason
):
    """A first read of an upload's progress decides where the wait stands."""
    assert decide_file_upload_progress(progress, "operation-1", None) == expected


def test_pending_upload_without_new_bytes_is_unchanged():
    """A pending upload whose stored bytes did not rise since the last read is unchanged."""
    progress = FileUploadProgress(operation_id="operation-1", outcome=FileUploadOutcome.PENDING, stored_bytes=2)

    assert decide_file_upload_progress(progress, "operation-1", progress) == FileUploadWaitStep.UNCHANGED


def test_free_name_is_declared_once():
    """A declaration answered at once is returned."""
    declare = functools.partial(answer, DECLARED_UPLOAD)

    assert declare_file_upload_when_free(declare, "report.pdf") == DECLARED_UPLOAD


async def test_free_name_is_declared_once_async():
    """A declaration answered at once is returned, asynchronously."""
    declare = functools.partial(answer_async, DECLARED_UPLOAD)

    assert await declare_file_upload_when_free_async(declare, "report.pdf") == DECLARED_UPLOAD


def test_other_declaration_refusal_is_raised():
    """A refusal other than a busy name is raised."""
    declare = functools.partial(refuse_declaration, httpx.Response(500))

    pytest.raises(httpx.HTTPStatusError, declare_file_upload_when_free, declare, "report.pdf")


async def test_other_declaration_refusal_is_raised_async():
    """A refusal other than a busy name is raised, asynchronously."""
    declare = functools.partial(refuse_declaration_async, httpx.Response(500))

    with pytest.raises(httpx.HTTPStatusError):
        await declare_file_upload_when_free_async(declare, "report.pdf")


def test_busy_name_past_wait_is_reported_busy():
    """A busy name whose ``Retry-After`` outlasts the wait is reported busy."""
    declare = functools.partial(refuse_declaration, build_busy_response("1000"))

    error_info = pytest.raises(FileUploadNotStoredError, declare_file_upload_when_free, declare, "report.pdf")

    assert error_info.value.reason == FileUploadNotStoredReason.BUSY


async def test_busy_name_past_wait_is_reported_busy_async():
    """A busy name whose ``Retry-After`` outlasts the wait is reported busy, asynchronously."""
    declare = functools.partial(refuse_declaration_async, build_busy_response("1000"))

    with pytest.raises(FileUploadNotStoredError) as error_info:
        await declare_file_upload_when_free_async(declare, "report.pdf")

    assert error_info.value.reason == FileUploadNotStoredReason.BUSY


def test_stored_file_ends_wait():
    """A first read showing the file stored returns its metadata."""
    read_progress = functools.partial(answer, STORED_PROGRESS)

    assert wait_file_stored(read_progress, "report.pdf", "operation-1") == STORED_FILE


async def test_stored_file_ends_wait_async():
    """A first read showing the file stored returns its metadata, asynchronously."""
    read_progress = functools.partial(answer_async, STORED_PROGRESS)

    assert await wait_file_stored_async(read_progress, "report.pdf", "operation-1") == STORED_FILE


def test_failed_upload_ends_wait():
    """A read showing the upload failed reports the file unstored with Pragmatiks' explanation."""
    read_progress = functools.partial(answer, FAILED_PROGRESS)

    error_info = pytest.raises(FileUploadNotStoredError, wait_file_stored, read_progress, "report.pdf", "operation-1")

    assert (error_info.value.reason, error_info.value.error_message) == (
        FileUploadNotStoredReason.FAILED,
        "The file could not be stored.",
    )


async def test_failed_upload_ends_wait_async():
    """A read showing the upload failed reports the file unstored with Pragmatiks' explanation, asynchronously."""
    read_progress = functools.partial(answer_async, FAILED_PROGRESS)

    with pytest.raises(FileUploadNotStoredError) as error_info:
        await wait_file_stored_async(read_progress, "report.pdf", "operation-1")

    assert (error_info.value.reason, error_info.value.error_message) == (
        FileUploadNotStoredReason.FAILED,
        "The file could not be stored.",
    )
