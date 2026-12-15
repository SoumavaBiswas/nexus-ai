"""Integration tests for document upload, ingestion, ChromaDB user isolation, and tool-using chat."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import chromadb
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models.document import DocumentStatus
from app.rag.embeddings import HashingFallbackEmbeddingFunction
from app.rag.ingestion import ingest_document
from app.rag.vector_store import ChromaVectorStore
from app.tools.bootstrap import build_default_tool_registry
from tests.integration.test_conversations_and_chat import parse_sse_events, register_user


@pytest.mark.asyncio
async def test_document_upload_ingestion_isolation_and_rag_chat(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    headers_a = await register_user(client, "rag_a@example.com")
    headers_b = await register_user(client, "rag_b@example.com")

    # Configure isolated ephemeral ChromaDB and tmp upload directory
    test_settings.upload_dir = str(tmp_path / "uploads")
    chroma_client = chromadb.EphemeralClient()
    vector_store = ChromaVectorStore(
        test_settings,
        client=chroma_client,
        embedding_function=HashingFallbackEmbeddingFunction(),
    )
    app = client._transport.app  # type: ignore[attr-defined]
    app.state.vector_store = vector_store
    app.state.tool_registry = build_default_tool_registry(test_settings, vector_store)
    app.state.document_task_dispatcher = lambda doc_id: f"fake-celery-{doc_id}"

    # Reject unsupported extension
    bad_ext = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
        headers=headers_a,
    )
    assert bad_ext.status_code == 400

    # Reject spoofed PDF
    spoof_pdf = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("fake.pdf", b"not a real pdf", "application/pdf")},
        headers=headers_a,
    )
    assert spoof_pdf.status_code == 400

    # Upload valid TXT document for User A
    doc_content = (
        b"Project Apollo Quarterly Report.\n"
        b"The latency target for Nexus AI P0 streaming is under 250 milliseconds.\n"
        b"The launch codename is Aurora-7.\n"
    )
    upload_resp = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("apollo_report.txt", doc_content, "text/plain")},
        headers=headers_a,
    )
    assert upload_resp.status_code == 201
    upload_data = upload_resp.json()
    assert upload_data["duplicate"] is False
    doc_id = upload_data["document"]["id"]
    assert upload_data["document"]["status"] == "pending"

    # Duplicate upload returns existing record gracefully
    dup_resp = await client.post(
        "/api/v1/documents/upload",
        files={"file": ("apollo_report_copy.txt", doc_content, "text/plain")},
        headers=headers_a,
    )
    assert dup_resp.status_code == 201
    assert dup_resp.json()["duplicate"] is True
    assert dup_resp.json()["document"]["id"] == doc_id

    # Run ingestion pipeline directly (simulating Celery worker)
    status_after = await ingest_document(
        session=db_session,
        document_id=uuid.UUID(doc_id),
        settings=test_settings,
        vector_store=vector_store,
    )
    assert status_after == DocumentStatus.COMPLETED

    # User A sees completed document with chunks; User B gets 404
    doc_detail = await client.get(f"/api/v1/documents/{doc_id}", headers=headers_a)
    assert doc_detail.status_code == 200
    assert doc_detail.json()["status"] == "completed"
    assert doc_detail.json()["chunk_count"] >= 1
    assert (await client.get(f"/api/v1/documents/{doc_id}", headers=headers_b)).status_code == 404

    # Verify vector store isolation: User B gets 0 results for User A's document content
    me_a = (await client.get("/api/v1/auth/me", headers=headers_a)).json()["id"]
    me_b = (await client.get("/api/v1/auth/me", headers=headers_b)).json()["id"]
    hits_a = vector_store.search(user_id=me_a, query="Aurora-7 codename")
    hits_b = vector_store.search(user_id=me_b, query="Aurora-7 codename")
    assert len(hits_a) >= 1
    assert "Aurora-7" in hits_a[0].text
    assert len(hits_b) == 0

    # End-to-end SSE chat invoking document_search tool and producing citations
    async def fake_classifier_complete(*_args: Any, **_kwargs: Any) -> str:
        return json.dumps(
            {
                "intent": "document_qa",
                "requires_tools": True,
                "tool_calls": [
                    {"name": "document_search", "arguments": {"query": "Aurora-7 codename"}}
                ],
            }
        )

    async def fake_stream_rag(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        yield "According to your report, the launch codename is Aurora-7 [1]."

    app.state.llm_gateway.complete = fake_classifier_complete
    app.state.llm_gateway.stream_text = fake_stream_rag

    chat_resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "What is the launch codename in my uploaded report?"},
        headers=headers_a,
    )
    assert chat_resp.status_code == 200
    events = parse_sse_events(chat_resp.text)
    names = [e[0] for e in events]
    assert "message_start" in names
    assert "tool_start" in names
    assert "tool_result" in names
    assert "citation" in names
    assert "text_delta" in names
    assert names[-1] == "completion"

    citation_payload = next(data for name, data in events if name == "citation")
    assert citation_payload["source_type"] == "document"
    assert citation_payload["filename"] == "apollo_report.txt"
    assert citation_payload["page_number"] == 1

    # Delete document cleans up DB and ChromaDB
    del_resp = await client.delete(f"/api/v1/documents/{doc_id}", headers=headers_a)
    assert del_resp.status_code == 204
    assert vector_store.search(user_id=me_a, query="Aurora-7 codename") == []
