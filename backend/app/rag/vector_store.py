"""ChromaDB vector store wrapper enforcing strict per-user metadata filtering."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import chromadb

from app.core.config import Settings
from app.rag.chunking import DocumentChunk
from app.rag.embeddings import build_embedding_function

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    text: str
    document_id: str
    filename: str
    page_number: int | None
    chunk_index: int
    score: float


class ChromaVectorStore:
    """User-isolated vector store backed by ChromaDB."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: Any = None,
        embedding_function: Any = None,
    ) -> None:
        self.settings = settings
        self._client = client
        self._embedding_function = embedding_function

    def _get_client(self) -> Any:
        if self._client is None:
            if self.settings.chroma_persist_dir:
                self._client = chromadb.PersistentClient(path=self.settings.chroma_persist_dir)
            else:
                self._client = chromadb.HttpClient(
                    host=self.settings.chroma_host,
                    port=self.settings.chroma_port,
                )
        return self._client

    def _get_collection(self) -> Any:
        client = self._get_client()
        if self._embedding_function is None:
            self._embedding_function = build_embedding_function(self.settings)
        return client.get_or_create_collection(
            name=self.settings.chroma_collection_name,
            embedding_function=self._embedding_function,
            metadata={"hnsw:space": "cosine"},
        )

    def add_chunks(self, chunks: list[DocumentChunk]) -> int:
        if not chunks:
            return 0
        collection = self._get_collection()
        collection.upsert(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.metadata for c in chunks],
        )
        return len(chunks)

    def search(
        self,
        *,
        user_id: str,
        query: str,
        top_k: int = 5,
        document_ids: list[str] | None = None,
    ) -> list[RetrievedChunk]:
        """Semantic search ALWAYS filtered by authenticated user_id."""
        collection = self._get_collection()

        if document_ids:
            where_filter: dict[str, Any] = {
                "$and": [
                    {"user_id": {"$eq": user_id}},
                    {"document_id": {"$in": document_ids}},
                ]
            }
        else:
            where_filter = {"user_id": {"$eq": user_id}}

        result = collection.query(
            query_texts=[query],
            n_results=top_k,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        retrieved: list[RetrievedChunk] = []
        for doc_text, meta, dist in zip(docs, metas, distances, strict=False):
            if not meta or meta.get("user_id") != user_id:
                # Defense-in-depth user isolation guard
                continue
            similarity = max(0.0, 1.0 - float(dist)) if dist is not None else 0.0
            retrieved.append(
                RetrievedChunk(
                    text=str(doc_text),
                    document_id=str(meta.get("document_id", "")),
                    filename=str(meta.get("filename", "document")),
                    page_number=int(meta["page_number"]) if meta.get("page_number") is not None else None,
                    chunk_index=int(meta.get("chunk_index", 0)),
                    score=round(similarity, 4),
                )
            )
        return retrieved

    def delete_document_chunks(self, *, user_id: str, document_id: str) -> None:
        """Delete all vector chunks owned by user_id for a specific document_id."""
        try:
            collection = self._get_collection()
            collection.delete(
                where={
                    "$and": [
                        {"user_id": {"$eq": user_id}},
                        {"document_id": {"$eq": document_id}},
                    ]
                }
            )
        except Exception as exc:
            logger.warning(
                "Failed to delete ChromaDB chunks for doc=%s: %s", document_id, type(exc).__name__
            )
