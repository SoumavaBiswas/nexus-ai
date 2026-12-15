"""Chat streaming service bridging FastAPI SSE with the LangGraph conversational workflow."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import Request
from langgraph.checkpoint.base import BaseCheckpointSaver
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.checkpointer import build_thread_id
from app.agents.graph import build_agent_graph
from app.agents.runtime import AgentRuntime, MemoryRetrieverProtocol, ToolRegistryProtocol
from app.agents.state import AgentState
from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.db.models.conversation import Conversation
from app.db.repositories.conversation_repo import ConversationRepository
from app.llm.gateway import LLMGateway
from app.llm.model_registry import resolve_model_alias

logger = logging.getLogger(__name__)

PostTurnHook = Callable[[uuid.UUID, uuid.UUID], None]


def _derive_title(message: str) -> str:
    """Create a concise conversation title from the initial user prompt."""
    clean = " ".join(message.strip().split())
    if not clean:
        return "New Conversation"
    if len(clean) <= 60:
        return clean
    return clean[:57].rstrip() + "..."


class ChatService:
    """Coordinates persistence, LangGraph execution, and SSE event streaming."""

    def __init__(
        self,
        *,
        db: AsyncSession,
        llm_gateway: LLMGateway,
        settings: Settings,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
        tool_registry: ToolRegistryProtocol | None = None,
        memory_retriever: MemoryRetrieverProtocol | None = None,
        post_turn_hook: PostTurnHook | None = None,
    ) -> None:
        self.db = db
        self.llm_gateway = llm_gateway
        self.settings = settings
        self.checkpointer = checkpointer
        self.tool_registry = tool_registry
        self.memory_retriever = memory_retriever
        self.post_turn_hook = post_turn_hook
        self.repo = ConversationRepository(db)

    async def prepare_turn(
        self,
        *,
        user_id: uuid.UUID,
        message: str,
        conversation_id: uuid.UUID | None,
        model_alias: str | None,
        regenerate: bool = False,
    ) -> tuple[Conversation, uuid.UUID, str, str]:
        """Validate ownership/inputs and persist or locate the user message for this turn."""
        resolved_model = resolve_model_alias(model_alias, self.settings.litellm_default_model)
        user_text = message.strip()

        if conversation_id is None:
            if regenerate:
                raise BadRequestError(
                    "conversation_id is required when regenerate=true.",
                    code="regenerate_requires_conversation",
                )
            if not user_text:
                raise BadRequestError("Message content cannot be empty.", code="empty_message")
            conversation = await self.repo.create(
                user_id=user_id,
                title=_derive_title(user_text),
                model_alias=resolved_model,
            )
            user_msg = await self.repo.add_message(
                conversation_id=conversation.id,
                user_id=user_id,
                role="user",
                content=user_text,
            )
            await self.db.commit()
            return conversation, user_msg.id, user_text, resolved_model

        conversation = await self.repo.get_for_user(conversation_id, user_id)
        if conversation is None:
            raise NotFoundError("Conversation not found.", code="conversation_not_found")

        if model_alias is not None and conversation.model_alias != resolved_model:
            conversation.model_alias = resolved_model

        if regenerate:
            await self.repo.delete_last_assistant_message(conversation.id, user_id)
            history = await self.repo.list_messages(conversation.id, user_id)
            last_user = next((m for m in reversed(history) if m.role == "user"), None)
            if last_user is None:
                raise BadRequestError(
                    "No user message found in conversation to regenerate.",
                    code="nothing_to_regenerate",
                )
            await self.db.commit()
            return conversation, last_user.id, last_user.content, resolved_model

        if not user_text:
            raise BadRequestError("Message content cannot be empty.", code="empty_message")

        if conversation.title == "New Conversation":
            conversation.title = _derive_title(user_text)

        user_msg = await self.repo.add_message(
            conversation_id=conversation.id,
            user_id=user_id,
            role="user",
            content=user_text,
        )
        await self.db.commit()
        return conversation, user_msg.id, user_text, resolved_model

    async def stream_prepared(
        self,
        *,
        request: Request,
        user_id: uuid.UUID,
        conversation: Conversation,
        user_message_id: uuid.UUID,
        effective_message: str,
        resolved_model: str,
        document_ids: list[uuid.UUID] | None = None,
    ) -> AsyncIterator[dict[str, str]]:
        """Execute the LangGraph workflow and yield explicit SSE event payloads."""
        queue: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()

        async def emit(event_type: str, data: dict[str, Any]) -> None:
            await queue.put((event_type, data))

        runtime = AgentRuntime(
            db=self.db,
            llm_gateway=self.llm_gateway,
            settings=self.settings,
            emit=emit,
            tool_registry=self.tool_registry,
            memory_retriever=self.memory_retriever,
        )
        compiled_graph = build_agent_graph(runtime, checkpointer=self.checkpointer)

        initial_state: AgentState = {
            "user_id": str(user_id),
            "conversation_id": str(conversation.id),
            "model_alias": resolved_model,
            "user_message": effective_message,
            "document_ids": [str(d) for d in (document_ids or [])],
            "max_tool_calls": self.settings.agent_max_tool_calls,
            "tool_call_count": 0,
        }
        thread_id = build_thread_id(str(user_id), str(conversation.id))
        config: dict[str, Any] = {
            "configurable": {"thread_id": thread_id},
            "metadata": {
                "conversation_id": str(conversation.id),
                "model_alias": resolved_model,
            },
            "tags": ["nexus-ai", "p0-agent", resolved_model],
        }

        yield {
            "event": "message_start",
            "data": json.dumps(
                {
                    "conversation_id": str(conversation.id),
                    "user_message_id": str(user_message_id),
                    "model_alias": resolved_model,
                    "title": conversation.title,
                },
                ensure_ascii=False,
            ),
        }

        final_state_holder: dict[str, Any] = {}

        async def run_graph() -> None:
            try:
                result = await compiled_graph.ainvoke(initial_state, config=config)
                final_state_holder["state"] = result
            except asyncio.CancelledError:
                logger.info("Chat stream cancelled by client (conv=%s)", conversation.id)
                raise
            except Exception as exc:
                logger.exception(
                    "LangGraph execution error (conv=%s): %s", conversation.id, type(exc).__name__
                )
                await emit(
                    "error",
                    {"code": "agent_execution_error", "message": "Failed to complete response."},
                )
            finally:
                await queue.put(None)

        graph_task = asyncio.create_task(run_graph())

        try:
            while True:
                if await request.is_disconnected():
                    graph_task.cancel()
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=0.25)
                except TimeoutError:
                    continue

                if item is None:
                    break

                event_name, payload = item
                yield {"event": event_name, "data": json.dumps(payload, ensure_ascii=False)}

            if not graph_task.cancelled():
                await graph_task

            final_state: dict[str, Any] = final_state_holder.get("state") or {}
            if final_state.get("error") and not final_state.get("assistant_response"):
                yield {
                    "event": "error",
                    "data": json.dumps(
                        {"code": "generation_error", "message": final_state["error"]},
                        ensure_ascii=False,
                    ),
                }
            elif final_state:
                if final_state.get("error"):
                    yield {
                        "event": "error",
                        "data": json.dumps(
                            {"code": "partial_generation_error", "message": final_state["error"]},
                            ensure_ascii=False,
                        ),
                    }
                tool_calls_summary = [
                    {
                        "call_id": r.get("call_id"),
                        "tool_name": r.get("tool_name"),
                        "status": r.get("status"),
                        "summary": r.get("summary") or r.get("error") or "",
                        "duration_ms": r.get("duration_ms"),
                    }
                    for r in (final_state.get("tool_results") or [])
                ]
                yield {
                    "event": "completion",
                    "data": json.dumps(
                        {
                            "conversation_id": str(conversation.id),
                            "message_id": final_state.get("persisted_message_id"),
                            "content": final_state.get("assistant_response", ""),
                            "model_alias": resolved_model,
                            "citations": final_state.get("citations") or [],
                            "tool_calls": tool_calls_summary,
                        },
                        ensure_ascii=False,
                    ),
                }
                if self.post_turn_hook is not None and final_state.get("persisted_message_id"):
                    try:
                        self.post_turn_hook(user_id, conversation.id)
                    except Exception as exc:
                        logger.warning("Post-turn hook failed: %s", type(exc).__name__)
        except asyncio.CancelledError:
            graph_task.cancel()
            raise
        finally:
            if not graph_task.done():
                graph_task.cancel()
                try:
                    await graph_task
                except (asyncio.CancelledError, Exception):
                    pass
