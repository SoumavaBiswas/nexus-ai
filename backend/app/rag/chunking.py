"""LangChain-based recursive text chunking with document & page provenance."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.extractors import ExtractedPage


@dataclass(frozen=True, slots=True)
class DocumentChunk:
    chunk_id: str
    text: str
    metadata: dict[str, Any]


def chunk_extracted_pages(
    pages: list[ExtractedPage],
    *,
    user_id: str,
    document_id: str,
    filename: str,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> list[DocumentChunk]:
    """Split extracted pages into overlapping chunks while preserving provenance metadata."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
        length_function=len,
    )

    chunks: list[DocumentChunk] = []
    chunk_idx = 0
    for page in pages:
        page_text = page.text.strip()
        if not page_text:
            continue
        pieces = splitter.split_text(page_text)
        for piece in pieces:
            cleaned = piece.strip()
            if not cleaned:
                continue
            metadata: dict[str, Any] = {
                "user_id": user_id,
                "document_id": document_id,
                "filename": filename,
                "chunk_index": chunk_idx,
            }
            if page.page_number is not None:
                metadata["page_number"] = page.page_number
            chunks.append(
                DocumentChunk(
                    chunk_id=f"{document_id}_chunk_{chunk_idx}",
                    text=cleaned,
                    metadata=metadata,
                )
            )
            chunk_idx += 1
    return chunks
