"""Text extraction for PDF, DOCX, and TXT documents preserving page metadata."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import docx2txt
from pypdf import PdfReader

ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".docx", ".txt"})

ALLOWED_CONTENT_TYPES: dict[str, set[str]] = {
    ".pdf": {"application/pdf", "application/octet-stream"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
        "application/zip",
    },
    ".txt": {"text/plain", "application/octet-stream"},
}


@dataclass(frozen=True, slots=True)
class ExtractedPage:
    page_number: int | None
    text: str


class DocumentExtractionError(ValueError):
    """Raised when a document cannot be parsed or contains no extractable text."""


def validate_file_magic(extension: str, header_bytes: bytes) -> None:
    """Basic file signature check to reject spoofed or corrupt uploads."""
    ext = extension.lower()
    if ext == ".pdf" and not header_bytes.startswith(b"%PDF"):
        raise DocumentExtractionError("Invalid PDF file signature.")
    if ext == ".docx" and not header_bytes.startswith(b"PK"):
        raise DocumentExtractionError("Invalid DOCX archive signature.")
    if ext == ".txt":
        # Reject binary files containing NUL bytes
        if b"\x00" in header_bytes:
            raise DocumentExtractionError("Invalid TXT file: binary content detected.")


def extract_document_pages(file_path: Path) -> tuple[list[ExtractedPage], int | None]:
    """Extract text segments and optional page count from PDF, DOCX, or TXT."""
    ext = file_path.suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentExtractionError(f"Unsupported document extension '{ext}'.")
    if not file_path.exists():
        raise DocumentExtractionError("Stored document file could not be found.")

    if ext == ".pdf":
        return _extract_pdf(file_path)
    if ext == ".docx":
        return _extract_docx(file_path)
    return _extract_txt(file_path)


def _extract_pdf(file_path: Path) -> tuple[list[ExtractedPage], int]:
    try:
        reader = PdfReader(str(file_path))
    except Exception as exc:
        raise DocumentExtractionError("Unable to parse PDF file.") from exc

    pages: list[ExtractedPage] = []
    total_pages = len(reader.pages)
    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:
            text = ""
        if text:
            pages.append(ExtractedPage(page_number=idx, text=text))

    if not pages:
        raise DocumentExtractionError("PDF contains no extractable text.")
    return pages, total_pages


def _extract_docx(file_path: Path) -> tuple[list[ExtractedPage], int | None]:
    try:
        text = (docx2txt.process(str(file_path)) or "").strip()
    except Exception as exc:
        raise DocumentExtractionError("Unable to parse DOCX file.") from exc

    if not text:
        raise DocumentExtractionError("DOCX document contains no extractable text.")
    return [ExtractedPage(page_number=1, text=text)], 1


def _extract_txt(file_path: Path) -> tuple[list[ExtractedPage], int]:
    try:
        raw = file_path.read_bytes()
        if b"\x00" in raw[:4096]:
            raise DocumentExtractionError("TXT file appears to contain binary data.")
        text = raw.decode("utf-8", errors="replace").strip()
    except DocumentExtractionError:
        raise
    except Exception as exc:
        raise DocumentExtractionError("Unable to read TXT file.") from exc

    if not text:
        raise DocumentExtractionError("TXT document is empty.")
    return [ExtractedPage(page_number=1, text=text)], 1
