from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class PdfValidationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PdfInspection:
    page_count: int
    sha256: str
    byte_size: int


def inspect_pdf(
    data: bytes, filename: str, content_type: str, *, max_bytes: int, max_pages: int
) -> PdfInspection:
    if len(data) > max_bytes:
        raise PdfValidationError("file_too_large", "The PDF exceeds the configured size limit.")
    if (
        not filename.lower().endswith(".pdf")
        or content_type.split(";", 1)[0].strip().lower() != "application/pdf"
    ):
        raise PdfValidationError("invalid_pdf_type", "Upload a PDF file.")
    if not data.startswith(b"%PDF-"):
        raise PdfValidationError("invalid_pdf", "The uploaded file is not a valid PDF.")
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise PdfValidationError("encrypted_pdf", "Password-protected PDFs are not supported.")
        page_count = len(reader.pages)
    except PdfValidationError:
        raise
    except (PdfReadError, ValueError, OSError, KeyError) as error:
        raise PdfValidationError("invalid_pdf", "The uploaded PDF could not be read.") from error
    if page_count < 1:
        raise PdfValidationError("invalid_pdf", "The PDF must contain at least one page.")
    if page_count > max_pages:
        raise PdfValidationError("too_many_pages", "The PDF exceeds the configured page limit.")
    return PdfInspection(page_count, hashlib.sha256(data).hexdigest(), len(data))
