# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded PDF type, structure, encryption, and page-count validation."""

from __future__ import annotations

import hashlib
import unicodedata
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class PdfValidationError(ValueError):
    """Raised when a PDF violates an upload acceptance rule."""

    def __init__(self, code: str, message: str) -> None:
        """Store a stable validation code with a safe explanation."""
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class PdfInspection:
    """Validated structural metadata used to create an immutable version."""

    page_count: int
    sha256: str
    byte_size: int


def inspect_pdf(
    data: bytes, filename: str, content_type: str, *, max_bytes: int, max_pages: int
) -> PdfInspection:
    """Validate bounded PDF bytes without extracting document text.

    Args:
        data: Uploaded PDF bytes.
        filename: Client filename, checked only for a `.pdf` suffix.
        content_type: Client media type, checked against `application/pdf`.
        max_bytes: Inclusive maximum upload size.
        max_pages: Inclusive maximum number of pages.

    Returns:
        The page count, SHA-256 digest, and byte length.

    Raises:
        PdfValidationError: If type, size, encryption, readability, or page bounds fail.
    """
    if len(data) > max_bytes:
        raise PdfValidationError(
            "file_too_large", "The PDF exceeds the configured size limit."
        )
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
            raise PdfValidationError(
                "encrypted_pdf", "Password-protected PDFs are not supported."
            )
        page_count = len(reader.pages)
    except PdfValidationError:
        raise
    except (PdfReadError, ValueError, OSError, KeyError) as error:
        raise PdfValidationError(
            "invalid_pdf", "The uploaded PDF could not be read."
        ) from error
    if page_count < 1:
        raise PdfValidationError(
            "invalid_pdf", "The PDF must contain at least one page."
        )
    if page_count > max_pages:
        raise PdfValidationError(
            "too_many_pages", "The PDF exceeds the configured page limit."
        )
    return PdfInspection(page_count, hashlib.sha256(data).hexdigest(), len(data))


def extract_pdf_page_texts(data: bytes) -> list[str]:
    """Return pypdf's selectable text for each page, using empty text if unavailable.

    Args:
        data: A previously size- and page-bounded PDF upload.

    Returns:
        One extracted text string per PDF page. Empty strings mark pages whose
        text could not be independently extracted, including image-only pages.

    Raises:
        PdfValidationError: If the PDF cannot be reopened for text extraction.
    """
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted:
            raise PdfValidationError(
                "encrypted_pdf", "Password-protected PDFs are not supported."
            )
        page_texts = []
        for page in reader.pages:
            try:
                page_texts.append(page.extract_text() or "")
            except (PdfReadError, ValueError, KeyError, UnicodeError):
                page_texts.append("")
        return page_texts
    except PdfValidationError:
        raise
    except (PdfReadError, ValueError, OSError, KeyError) as error:
        raise PdfValidationError(
            "invalid_pdf", "The uploaded PDF could not be read."
        ) from error


def excerpt_matches_page_text(excerpt: str, page_text: str) -> bool:
    """Match a quoted excerpt after Unicode and whitespace normalization.

    Args:
        excerpt: Model-returned text asserted to be quoted from a page.
        page_text: Selectable text extracted from that PDF page by pypdf.

    Returns:
        Whether the non-empty excerpt occurs in the normalized page text.
    """
    normalized_excerpt = " ".join(
        unicodedata.normalize("NFKC", excerpt).split()
    ).casefold()
    normalized_page_text = " ".join(
        unicodedata.normalize("NFKC", page_text).split()
    ).casefold()
    return bool(normalized_excerpt and normalized_excerpt in normalized_page_text)
