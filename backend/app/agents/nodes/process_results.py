"""Node: Process tool results, wrap untrusted outputs, and build citations."""

from __future__ import annotations

from typing import Any

from app.agents.runtime import AgentRuntime
from app.agents.state import AgentState
from app.llm.prompts import wrap_untrusted_data


def make_process_results_node(runtime: AgentRuntime):
    async def process_results(state: AgentState) -> dict[str, Any]:
        tool_results = state.get("tool_results") or []
        if not tool_results:
            return {"processed_context": "", "citations": []}

        context_sections: list[str] = []
        citations: list[dict[str, Any]] = []
        seen_keys: set[tuple[str | None, str | None, int | None]] = set()

        for res in tool_results:
            tool_name = res.get("tool_name", "unknown")
            status = res.get("status", "success")
            if status != "success":
                err_msg = res.get("error") or "Tool failed to execute."
                context_sections.append(f"Tool `{tool_name}` failed: {err_msg}")
                continue

            raw_output = str(res.get("output", "")).strip()
            tool_citations = res.get("citations") or []

            # Register deduplicated citations with 1-based indices
            local_citation_notes: list[str] = []
            for cit in tool_citations:
                dedup_key = (
                    cit.get("url"),
                    cit.get("document_id"),
                    cit.get("page_number"),
                )
                if dedup_key in seen_keys and any(dedup_key):
                    continue
                seen_keys.add(dedup_key)
                idx = len(citations) + 1
                indexed_cit = {
                    "index": idx,
                    "source_type": cit.get("source_type", "web"),
                    "title": cit.get("title") or cit.get("filename") or f"Source {idx}",
                    "url": cit.get("url"),
                    "document_id": cit.get("document_id"),
                    "filename": cit.get("filename"),
                    "page_number": cit.get("page_number"),
                    "snippet": cit.get("snippet", ""),
                }
                citations.append(indexed_cit)
                await runtime.emit("citation", indexed_cit)

                loc_info = f"[{idx}] {indexed_cit['title']}"
                if indexed_cit.get("page_number") is not None:
                    loc_info += f" (page {indexed_cit['page_number']})"
                if indexed_cit.get("url"):
                    loc_info += f" - {indexed_cit['url']}"
                local_citation_notes.append(loc_info)

            if res.get("untrusted", True):
                tag = (
                    "untrusted_document_chunk"
                    if tool_name == "document_search"
                    else "untrusted_tool_output"
                )
                wrapped = wrap_untrusted_data(tag, raw_output)
            else:
                wrapped = raw_output

            section = f"### Tool Result: {tool_name}\n{wrapped}"
            if local_citation_notes:
                section += "\nSources:\n" + "\n".join(local_citation_notes)
            context_sections.append(section)

        return {
            "processed_context": "\n\n".join(context_sections),
            "citations": citations,
        }

    return process_results
