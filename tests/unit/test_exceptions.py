"""Unit tests of the messages the SDK's exceptions build from what they carry."""

import errno

from pragma_sdk.exceptions import (
    FileUploadNotStoredError,
    FileUploadNotStoredReason,
    RenamedWheelWriteError,
    ResourceFailedError,
)


RESOURCE_ID = "shop::acme/postgres::database::orders"
"""Fully-qualified identity of the failed resource."""

FILE_NAME = "report.pdf"
"""Name of the uploaded file in its project."""


def test_failed_resource_without_error_is_named_alone():
    """A failed resource that recorded no error is named without a reason."""
    assert str(ResourceFailedError(RESOURCE_ID)) == f"Resource {RESOURCE_ID} failed"


def test_renamed_wheel_write_error_names_reason():
    """The message names what the operating system reported without the path, else the error's type."""
    disk_full = OSError(errno.ENOSPC, "No space left on device", "/wheels/fubar_postgresql-1.0.0-py3-none-any.whl")

    assert str(RenamedWheelWriteError(disk_full)) == (
        "Could not write the renamed copy of the wheel: No space left on device."
    )
    assert str(RenamedWheelWriteError(PermissionError())) == (
        "Could not write the renamed copy of the wheel: PermissionError."
    )


def test_reason_message_says_what_to_do():
    """Each reason has its own sentence naming the file and what to do next."""
    messages = {
        reason: FileUploadNotStoredError(FILE_NAME, reason).build_reason_message()
        for reason in FileUploadNotStoredReason
    }

    assert messages == {
        FileUploadNotStoredReason.CHANGED: "report.pdf changed while it was being uploaded. Upload it again.",
        FileUploadNotStoredReason.SUPERSEDED: (
            "An upload of other content for report.pdf replaced this one. Upload it again."
        ),
        FileUploadNotStoredReason.FAILED: "Pragmatiks could not store report.pdf. Upload it again.",
        FileUploadNotStoredReason.EXPIRED: (
            "The upload of report.pdf did not reach storage before its address expired. Upload it again."
        ),
        FileUploadNotStoredReason.DELETED: "report.pdf was deleted or replaced after it was stored. Upload it again.",
        FileUploadNotStoredReason.BUSY: (
            "report.pdf is still busy: an upload of other content is being stored, "
            "or the file is being deleted. Upload it again once that ends."
        ),
    }


def test_declared_upload_message_names_operation():
    """A declared upload's message ends with its operation, after Pragmatiks' explanation when it gave one."""
    explained = FileUploadNotStoredError(
        FILE_NAME, FileUploadNotStoredReason.FAILED, "operation-1", "The file could not be scanned. Upload it again."
    )
    unexplained = FileUploadNotStoredError(FILE_NAME, FileUploadNotStoredReason.FAILED, "operation-1")

    assert str(explained) == "The file could not be scanned. Upload it again. Upload operation operation-1."
    assert str(unexplained) == "Pragmatiks could not store report.pdf. Upload it again. Upload operation operation-1."


def test_undeclared_upload_message_omits_operation():
    """An upload that ended before it was declared is named by its reason alone."""
    error = FileUploadNotStoredError(FILE_NAME, FileUploadNotStoredReason.CHANGED)

    assert str(error) == "report.pdf changed while it was being uploaded. Upload it again."
