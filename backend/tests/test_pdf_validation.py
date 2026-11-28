from __future__ import annotations

from io import BytesIO

import pytest
from pypdf import PdfWriter

from app.pdf_validation import PdfValidationError, inspect_pdf


def make_pdf(page_count: int) -> bytes:
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=612, height=792)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_inspect_pdf_accepts_a_valid_pdf_and_returns_page_count_and_hash():
    data = make_pdf(2)

    result = inspect_pdf(data, "resume.pdf", "application/pdf", max_bytes=100_000, max_pages=20)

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
def test_inspect_pdf_rejects_invalid_type_or_signature(data, filename, content_type, code):
    with pytest.raises(PdfValidationError) as failure:
        inspect_pdf(data, filename, content_type, max_bytes=100_000, max_pages=20)

    assert failure.value.code == code


def test_inspect_pdf_rejects_files_over_configured_byte_limit():
    data = make_pdf(1)

    with pytest.raises(PdfValidationError) as failure:
        inspect_pdf(data, "resume.pdf", "application/pdf", max_bytes=len(data) - 1, max_pages=20)

    assert failure.value.code == "file_too_large"


def test_inspect_pdf_rejects_page_count_above_limit():
    with pytest.raises(PdfValidationError) as failure:
        inspect_pdf(make_pdf(2), "resume.pdf", "application/pdf", max_bytes=100_000, max_pages=1)

    assert failure.value.code == "too_many_pages"


def test_inspect_pdf_rejects_encrypted_documents():
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.encrypt("synthetic-password")
    output = BytesIO()
    writer.write(output)

    with pytest.raises(PdfValidationError) as failure:
        inspect_pdf(
            output.getvalue(), "resume.pdf", "application/pdf", max_bytes=100_000, max_pages=20
        )

    assert failure.value.code == "encrypted_pdf"
