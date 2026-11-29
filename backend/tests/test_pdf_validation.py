"""PDF boundary tests using generated synthetic files."""

from __future__ import annotations

from io import BytesIO

import pytest
from pypdf import PdfWriter

from app.pdf_validation import PdfValidationError, inspect_pdf


def make_pdf(page_count: int) -> bytes:
    """Build a synthetic PDF with the requested number of blank pages."""
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=612, height=792)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_inspect_pdf_accepts_a_valid_pdf_and_returns_page_count_and_hash() -> None:
    """Return the actual page count and a stable-length SHA-256 digest."""
    data = make_pdf(2)

    result = inspect_pdf(
        data, "resume.pdf", "application/pdf", max_bytes=100_000, max_pages=20
    )

    assert result.page_count == 2
    assert len(result.sha256) == 64


@pytest.mark.parametrize(
    ("data", "filename", "content_type", "code"),
    [
        (b"not a pdf", "resume.pdf", "application/pdf", "invalid_pdf"),
        (make_pdf(1), "resume.txt", "application/pdf", "invalid_pdf_type"),
        (make_pdf(1), "resume.pdf", "text/plain", "invalid_pdf_type"),
    ],
)
def test_inspect_pdf_rejects_invalid_type_or_signature(
    data: bytes, filename: str, content_type: str, code: str
) -> None:
    """Reject mismatched filename/media type and invalid PDF signatures."""
    with pytest.raises(PdfValidationError) as failure:
        inspect_pdf(data, filename, content_type, max_bytes=100_000, max_pages=20)

    assert failure.value.code == code


def test_inspect_pdf_rejects_files_over_configured_byte_limit() -> None:
    """Reject bytes beyond the configured upload limit."""
    data = make_pdf(1)

    with pytest.raises(PdfValidationError) as failure:
        inspect_pdf(
            data, "resume.pdf", "application/pdf", max_bytes=len(data) - 1, max_pages=20
        )

    assert failure.value.code == "file_too_large"


def test_inspect_pdf_rejects_page_count_above_limit() -> None:
    """Reject PDFs with more pages than the configured maximum."""
    with pytest.raises(PdfValidationError) as failure:
        inspect_pdf(
            make_pdf(2), "resume.pdf", "application/pdf", max_bytes=100_000, max_pages=1
        )

    assert failure.value.code == "too_many_pages"


def test_inspect_pdf_rejects_encrypted_documents() -> None:
    """Reject password-protected synthetic PDFs."""
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("synthetic-password")
    output = BytesIO()
    writer.write(output)

    with pytest.raises(PdfValidationError) as failure:
        inspect_pdf(
            output.getvalue(),
            "resume.pdf",
            "application/pdf",
            max_bytes=100_000,
            max_pages=20,
        )

    assert failure.value.code == "encrypted_pdf"
