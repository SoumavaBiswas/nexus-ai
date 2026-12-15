"use client";

import { useState } from "react";
import {
  Bot,
  Check,
  Copy,
  ExternalLink,
  FileText,
  Loader2,
  RefreshCw,
  User as UserIcon,
  Wrench,
  CheckCircle2,
  AlertTriangle,
} from "lucide-react";
import MarkdownRenderer from "./MarkdownRenderer";
import type { ChatMessage } from "@/lib/types";

interface MessageBubbleProps {
  message: ChatMessage;
  isLatestAssistant: boolean;
  isStreaming: boolean;
  onRegenerate?: () => void;
}

export default function MessageBubble({
  message,
  isLatestAssistant,
  isStreaming,
  onRegenerate,
}: MessageBubbleProps) {
  const [copied, setCopied] = useState(false);
  const isUser = message.role === "user";

  const handleCopyMessage = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // clipboard unavailable
    }
  };

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="flex max-w-[85%] items-start gap-3 sm:max-w-[75%]">
          <div className="rounded-2xl rounded-tr-sm bg-[#1f293d] border border-[#2d3b57] px-4 py-3 text-sm leading-relaxed text-slate-100 whitespace-pre-wrap break-words">
            {message.content}
          </div>
          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#243047] text-slate-200 border border-[#324261]">
            <UserIcon className="h-4 w-4" />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-3">
      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-600/20 text-blue-400 border border-blue-500/30">
        <Bot className="h-4 w-4" />
      </div>

      <div className="min-w-0 flex-1 space-y-3">
        {/* Tool execution indicators */}
        {message.tool_calls && message.tool_calls.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {message.tool_calls.map((tc) => (
              <div
                key={tc.call_id}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#242c3c] bg-[#131824] px-2.5 py-1 text-xs text-slate-300"
              >
                {tc.status === "running" ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-blue-400" />
                ) : tc.status === "error" ? (
                  <AlertTriangle className="h-3.5 w-3.5 text-amber-400" />
                ) : (
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                )}
                <Wrench className="h-3 w-3 text-slate-400" />
                <span className="font-mono text-[11px] text-slate-200">{tc.tool_name}</span>
                {tc.summary && (
                  <span className="max-w-[220px] truncate text-slate-400">· {tc.summary}</span>
                )}
                {tc.duration_ms !== undefined && tc.status !== "running" && (
                  <span className="text-[10px] text-slate-500">{Math.round(tc.duration_ms)}ms</span>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Assistant content */}
        <div className="rounded-2xl rounded-tl-sm border border-[#1d2331] bg-[#11151f] px-4 py-3.5 text-slate-100">
          {message.content ? (
            <MarkdownRenderer content={message.content} />
          ) : message.isStreaming ? (
            <div className="flex items-center gap-2 text-sm text-slate-400">
              <Loader2 className="h-4 w-4 animate-spin text-blue-400" />
              <span>Thinking...</span>
            </div>
          ) : null}
          {message.isStreaming && message.content && (
            <span className="ml-1 inline-block h-4 w-1.5 animate-pulse bg-blue-400 align-middle" />
          )}
        </div>

        {/* Citations & sources */}
        {message.citations && message.citations.length > 0 && (
          <div className="rounded-xl border border-[#1f2636] bg-[#0f131c] p-3">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Sources ({message.citations.length})
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {message.citations.map((cit) => (
                <div
                  key={`${cit.index}-${cit.url || cit.document_id || cit.title}`}
                  className="flex flex-col gap-1 rounded-lg border border-[#222a3a] bg-[#141925] p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-medium text-slate-200 truncate">
                      <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded bg-blue-500/20 text-[10px] font-semibold text-blue-300">
                        {cit.index}
                      </span>
                      {cit.source_type === "document" ? (
                        <FileText className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
                      ) : (
                        <ExternalLink className="h-3.5 w-3.5 shrink-0 text-blue-400" />
                      )}
                      {cit.url ? (
                        <a
                          href={cit.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="truncate text-blue-300 hover:underline"
                        >
                          {cit.title}
                        </a>
                      ) : (
                        <span className="truncate">{cit.filename || cit.title}</span>
                      )}
                    </span>
                    {cit.page_number !== null && cit.page_number !== undefined && (
                      <span className="shrink-0 rounded bg-[#1d2436] px-1.5 py-0.5 text-[10px] text-slate-300">
                        p. {cit.page_number}
                      </span>
                    )}
                  </div>
                  {cit.snippet && (
                    <p className="line-clamp-2 text-[11px] leading-relaxed text-slate-400">
                      {cit.snippet}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Message actions */}
        {!message.isStreaming && message.content && (
          <div className="flex items-center gap-2 pl-1">
            <button
              type="button"
              onClick={handleCopyMessage}
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-slate-400 transition hover:bg-[#191f2e] hover:text-slate-200"
              title="Copy message"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-400" />
                  <span className="text-emerald-400">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  <span>Copy</span>
                </>
              )}
            </button>

            {isLatestAssistant && onRegenerate && (
              <button
                type="button"
                disabled={isStreaming}
                onClick={onRegenerate}
                className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-slate-400 transition hover:bg-[#191f2e] hover:text-slate-200 disabled:opacity-50"
                title="Regenerate response"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>Regenerate</span>
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
