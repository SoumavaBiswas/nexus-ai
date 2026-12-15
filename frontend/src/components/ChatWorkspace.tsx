"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Brain,
  FileText,
  Loader2,
  Menu,
  Paperclip,
  RefreshCw,
  Send,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import AuthPanel from "./AuthPanel";
import DocumentsModal from "./DocumentsModal";
import MemoriesModal from "./MemoriesModal";
import MessageBubble from "./MessageBubble";
import Sidebar from "./Sidebar";
import {
  ApiError,
  deleteConversation,
  fetchCurrentUser,
  fetchModels,
  getConversation,
  getStoredToken,
  listConversations,
  listDocuments,
  listMemories,
  setStoredToken,
  streamChatTurn,
  updateConversation,
  uploadDocument,
} from "@/lib/api";
import type {
  ChatMessage,
  ConversationSummary,
  DocumentItem,
  MemoryItem,
  ModelInfo,
  User,
} from "@/lib/types";

const STARTER_PROMPTS = [
  {
    title: "Exact Calculation",
    prompt: "Calculate (482.75 * 16) + sqrt(1444) and explain each step.",
  },
  {
    title: "Live Web Research",
    prompt: "Search the web for the latest LangGraph release highlights and cite sources.",
  },
  {
    title: "Document Q&A (RAG)",
    prompt: "Summarize the key takeaways from my uploaded documents with citations.",
  },
  {
    title: "Timezone & Date",
    prompt: "What is the current date and time in UTC, America/New_York, and Asia/Kolkata?",
  },
];

export default function ChatWorkspace() {
  const [authLoading, setAuthLoading] = useState(true);
  const [user, setUser] = useState<User | null>(null);

  const [models, setModels] = useState<ModelInfo[]>([
    {
      alias: "nexus-chat",
      display_name: "Nexus Chat",
      description: "Default assistant",
      supports_tools: true,
      supports_streaming: true,
      is_default: true,
    },
  ]);
  const [selectedModel, setSelectedModel] = useState("nexus-chat");

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);

  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([]);
  const [memories, setMemories] = useState<MemoryItem[]>([]);

  const [input, setInput] = useState("");
  const [isStreaming, setIsStreaming] = useState(false);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [connectionLost, setConnectionLost] = useState(false);

  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [docsModalOpen, setDocsModalOpen] = useState(false);
  const [memoriesModalOpen, setMemoriesModalOpen] = useState(false);
  const [quickUploading, setQuickUploading] = useState(false);

  const abortControllerRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const quickFileInputRef = useRef<HTMLInputElement | null>(null);

  const loadWorkspaceData = useCallback(async () => {
    try {
      const [convList, modelList, docList, memList] = await Promise.all([
        listConversations(),
        fetchModels(),
        listDocuments(),
        listMemories(),
      ]);
      setConversations(convList);
      if (modelList.length > 0) {
        setModels(modelList);
        const def = modelList.find((m) => m.is_default) || modelList[0];
        setSelectedModel((prev) =>
          modelList.some((m) => m.alias === prev) ? prev : def.alias,
        );
      }
      setDocuments(docList);
      setMemories(memList);
      setConnectionLost(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setStoredToken(null);
        setUser(null);
        return;
      }
      setConnectionLost(true);
      setBannerError("Unable to sync workspace data with the server.");
    }
  }, []);

  // Bootstrap session on mount
  useEffect(() => {
    const init = async () => {
      const token = getStoredToken();
      if (!token) {
        setAuthLoading(false);
        return;
      }
      try {
        const me = await fetchCurrentUser();
        setUser(me);
        await loadWorkspaceData();
      } catch {
        setStoredToken(null);
        setUser(null);
      } finally {
        setAuthLoading(false);
      }
    };
    void init();
  }, [loadWorkspaceData]);

  // Smooth auto-scroll on new messages / deltas
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleAuthenticated = async (authedUser: User) => {
    setUser(authedUser);
    setBannerError(null);
    await loadWorkspaceData();
  };

  const handleLogout = () => {
    abortControllerRef.current?.abort();
    setStoredToken(null);
    setUser(null);
    setConversations([]);
    setActiveConversationId(null);
    setMessages([]);
    setDocuments([]);
    setMemories([]);
    setSelectedDocumentIds([]);
  };

  const handleSelectConversation = async (id: string) => {
    if (isStreaming) {
      abortControllerRef.current?.abort();
    }
    setActiveConversationId(id);
    setLoadingMessages(true);
    setBannerError(null);
    try {
      const detail = await getConversation(id);
      setMessages(detail.messages);
      setSelectedModel(detail.model_alias);
      setConnectionLost(false);
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.message : "Failed to load conversation.");
    } finally {
      setLoadingMessages(false);
    }
  };

  const handleNewChat = () => {
    if (isStreaming) {
      abortControllerRef.current?.abort();
    }
    setActiveConversationId(null);
    setMessages([]);
    setBannerError(null);
  };

  const handleRenameConversation = async (id: string, newTitle: string) => {
    try {
      const updated = await updateConversation(id, { title: newTitle });
      setConversations((prev) => prev.map((c) => (c.id === id ? updated : c)));
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.message : "Failed to rename conversation.");
    }
  };

  const handleDeleteConversation = async (id: string) => {
    try {
      await deleteConversation(id);
      setConversations((prev) => prev.filter((c) => c.id !== id));
      if (activeConversationId === id) {
        setActiveConversationId(null);
        setMessages([]);
      }
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.message : "Failed to delete conversation.");
    }
  };

  const handleQuickUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setQuickUploading(true);
    setBannerError(null);
    try {
      const res = await uploadDocument(file);
      const refreshed = await listDocuments();
      setDocuments(refreshed);
      if (res.document.status === "completed") {
        setSelectedDocumentIds((prev) =>
          prev.includes(res.document.id) ? prev : [...prev, res.document.id],
        );
      }
      setDocsModalOpen(true);
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.message : "Document upload failed.");
    } finally {
      setQuickUploading(false);
      if (quickFileInputRef.current) quickFileInputRef.current.value = "";
    }
  };

  const runStream = async (promptText: string, regenerate = false) => {
    if (isStreaming) return;
    if (!regenerate && !promptText.trim()) return;

    setBannerError(null);
    setConnectionLost(false);
    setIsStreaming(true);

    const tempAssistantId = `temp-assistant-${Date.now()}`;
    const nowIso = new Date().toISOString();

    if (regenerate) {
      setMessages((prev) => {
        const copy = [...prev];
        if (copy.length > 0 && copy[copy.length - 1].role === "assistant") {
          copy.pop();
        }
        return [
          ...copy,
          {
            id: tempAssistantId,
            conversation_id: activeConversationId || "",
            role: "assistant",
            content: "",
            sequence_number: copy.length + 1,
            tool_calls: [],
            citations: [],
            created_at: nowIso,
            isStreaming: true,
          },
        ];
      });
    } else {
      const tempUserId = `temp-user-${Date.now()}`;
      setInput("");
      setMessages((prev) => [
        ...prev,
        {
          id: tempUserId,
          conversation_id: activeConversationId || "",
          role: "user",
          content: promptText.trim(),
          sequence_number: prev.length + 1,
          tool_calls: [],
          citations: [],
          created_at: nowIso,
        },
        {
          id: tempAssistantId,
          conversation_id: activeConversationId || "",
          role: "assistant",
          content: "",
          sequence_number: prev.length + 2,
          tool_calls: [],
          citations: [],
          created_at: nowIso,
          isStreaming: true,
        },
      ]);
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;

    try {
      await streamChatTurn(
        {
          conversation_id: activeConversationId,
          message: regenerate ? "" : promptText.trim(),
          model_alias: selectedModel,
          regenerate,
          document_ids: selectedDocumentIds.length > 0 ? selectedDocumentIds : undefined,
        },
        {
          onMessageStart: (data) => {
            setActiveConversationId(data.conversation_id);
            setConversations((prev) => {
              const exists = prev.some((c) => c.id === data.conversation_id);
              const entry: ConversationSummary = {
                id: data.conversation_id,
                title: data.title,
                model_alias: data.model_alias,
                created_at: nowIso,
                updated_at: new Date().toISOString(),
              };
              if (!exists) return [entry, ...prev];
              return [entry, ...prev.filter((c) => c.id !== data.conversation_id)];
            });
          },
          onToolStart: (toolData) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? {
                      ...m,
                      tool_calls: [
                        ...m.tool_calls,
                        {
                          call_id: toolData.call_id,
                          tool_name: toolData.tool_name,
                          arguments: toolData.arguments,
                          status: "running",
                        },
                      ],
                    }
                  : m,
              ),
            );
          },
          onToolResult: (resData) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? {
                      ...m,
                      tool_calls: m.tool_calls.map((tc) =>
                        tc.call_id === resData.call_id
                          ? {
                              ...tc,
                              status: resData.status,
                              summary: resData.summary,
                              duration_ms: resData.duration_ms,
                            }
                          : tc,
                      ),
                    }
                  : m,
              ),
            );
          },
          onCitation: (cit) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? { ...m, citations: [...m.citations, cit] }
                  : m,
              ),
            );
          },
          onTextDelta: (delta) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId ? { ...m, content: m.content + delta } : m,
              ),
            );
          },
          onCompletion: (comp) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? {
                      ...m,
                      id: comp.message_id || m.id,
                      conversation_id: comp.conversation_id,
                      content: comp.content || m.content,
                      citations: comp.citations.length > 0 ? comp.citations : m.citations,
                      tool_calls: comp.tool_calls.length > 0 ? comp.tool_calls : m.tool_calls,
                      isStreaming: false,
                    }
                  : m,
              ),
            );
            // Background memory extraction runs asynchronously; refresh memories shortly after
            setTimeout(() => {
              void listMemories()
                .then(setMemories)
                .catch(() => {});
            }, 3000);
          },
          onError: (errData) => {
            setBannerError(errData.message || "An error occurred while generating the response.");
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId ? { ...m, isStreaming: false } : m,
              ),
            );
          },
        },
        controller.signal,
      );
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === tempAssistantId
              ? {
                  ...m,
                  content: m.content || "_Generation stopped._",
                  isStreaming: false,
                }
              : m,
          ),
        );
      } else if (err instanceof ApiError) {
        if (err.status === 401) {
          handleLogout();
          return;
        }
        setBannerError(err.message);
        setMessages((prev) => prev.filter((m) => m.id !== tempAssistantId));
      } else {
        setConnectionLost(true);
        setBannerError("Connection interrupted while streaming. Please reconnect and try again.");
        setMessages((prev) =>
          prev.map((m) => (m.id === tempAssistantId ? { ...m, isStreaming: false } : m)),
        );
      }
    } finally {
      abortControllerRef.current = null;
      setIsStreaming(false);
      // Ensure the placeholder bubble never stays stuck on "Thinking..." if the stream ends early
      setMessages((prev) =>
        prev
          .map((m) => (m.id === tempAssistantId ? { ...m, isStreaming: false } : m))
          .filter((m) => !(m.id === tempAssistantId && !m.content && m.tool_calls.length === 0)),
      );
    }
  };

  const handleStopGeneration = () => {
    abortControllerRef.current?.abort();
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void runStream(input, false);
    }
  };

  if (authLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#0b0d12] text-slate-300">
        <div className="flex items-center gap-2.5 text-sm">
          <Loader2 className="h-5 w-5 animate-spin text-blue-400" />
          <span>Loading Nexus AI...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <AuthPanel onAuthenticated={handleAuthenticated} />;
  }

  const activeConversation = conversations.find((c) => c.id === activeConversationId) || null;
  const lastAssistantIdx = (() => {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      if (messages[i].role === "assistant") return i;
    }
    return -1;
  })();

  const selectedDocs = documents.filter((d) => selectedDocumentIds.includes(d.id));

  return (
    <div className="flex h-screen overflow-hidden bg-[#0b0d12] text-slate-100">
      <Sidebar
        user={user}
        conversations={conversations}
        activeConversationId={activeConversationId}
        documentCount={documents.length}
        memoryCount={memories.length}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
        onNewChat={handleNewChat}
        onSelectConversation={(id) => void handleSelectConversation(id)}
        onRenameConversation={handleRenameConversation}
        onDeleteConversation={handleDeleteConversation}
        onOpenDocuments={() => setDocsModalOpen(true)}
        onOpenMemories={() => setMemoriesModalOpen(true)}
        onLogout={handleLogout}
      />

      {/* Main chat column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top bar */}
        <header className="flex items-center justify-between gap-3 border-b border-[#1c2230] bg-[#0e1118]/90 px-4 py-3 backdrop-blur-sm">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-[#1a2132] hover:text-white lg:hidden"
              aria-label="Open sidebar"
            >
              <Menu className="h-5 w-5" />
            </button>
            <h1 className="truncate text-sm font-semibold text-white">
              {activeConversation ? activeConversation.title : "New Conversation"}
            </h1>
          </div>

          <div className="flex items-center gap-2">
            {/* Model alias selector */}
            <select
              aria-label="Select model"
              value={selectedModel}
              disabled={isStreaming}
              onChange={(e) => setSelectedModel(e.target.value)}
              className="rounded-lg border border-[#262f42] bg-[#141925] px-2.5 py-1.5 text-xs font-medium text-slate-200 outline-none focus:border-blue-500 disabled:opacity-60"
            >
              {models.map((m) => (
                <option key={m.alias} value={m.alias}>
                  {m.display_name} ({m.alias})
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => setDocsModalOpen(true)}
              className="hidden sm:inline-flex items-center gap-1.5 rounded-lg border border-[#262f42] bg-[#141925] px-2.5 py-1.5 text-xs text-slate-300 transition hover:bg-[#1c2334] hover:text-white"
            >
              <FileText className="h-3.5 w-3.5 text-emerald-400" />
              <span>Docs</span>
            </button>

            <button
              type="button"
              onClick={() => setMemoriesModalOpen(true)}
              className="hidden sm:inline-flex items-center gap-1.5 rounded-lg border border-[#262f42] bg-[#141925] px-2.5 py-1.5 text-xs text-slate-300 transition hover:bg-[#1c2334] hover:text-white"
            >
              <Brain className="h-3.5 w-3.5 text-violet-400" />
              <span>Memory</span>
            </button>
          </div>
        </header>

        {/* Error / reconnect banner */}
        {bannerError && (
          <div className="flex items-center justify-between gap-3 border-b border-red-500/30 bg-red-500/10 px-4 py-2 text-xs text-red-200">
            <div className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0 text-red-400" />
              <span>{bannerError}</span>
            </div>
            <div className="flex items-center gap-2">
              {connectionLost && (
                <button
                  type="button"
                  onClick={() => void loadWorkspaceData()}
                  className="inline-flex items-center gap-1 rounded bg-red-500/20 px-2.5 py-1 text-red-100 hover:bg-red-500/30"
                >
                  <RefreshCw className="h-3 w-3" />
                  Reconnect
                </button>
              )}
              <button
                type="button"
                onClick={() => setBannerError(null)}
                className="rounded p-0.5 text-red-300 hover:text-white"
                aria-label="Dismiss error"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {/* Messages viewport */}
        <main className="flex-1 overflow-y-auto px-4 py-6">
          <div className="mx-auto max-w-3xl space-y-6">
            {loadingMessages ? (
              <div className="flex items-center justify-center py-20 text-sm text-slate-400">
                <Loader2 className="mr-2 h-4 w-4 animate-spin text-blue-400" />
                Loading conversation...
              </div>
            ) : messages.length === 0 ? (
              <div className="py-12 text-center">
                <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-blue-600/20 text-blue-400 border border-blue-500/30">
                  <Sparkles className="h-6 w-6" />
                </div>
                <h2 className="text-xl font-semibold text-white">How can Nexus AI help today?</h2>
                <p className="mx-auto mt-1.5 max-w-md text-sm text-slate-400">
                  Ask anything, run web searches, evaluate math, or upload PDF/DOCX/TXT documents for cited answers.
                </p>

                <div className="mt-8 grid gap-3 text-left sm:grid-cols-2">
                  {STARTER_PROMPTS.map((item) => (
                    <button
                      key={item.title}
                      type="button"
                      onClick={() => void runStream(item.prompt, false)}
                      className="rounded-xl border border-[#1f2636] bg-[#111520] p-4 transition hover:border-blue-500/40 hover:bg-[#151b2a]"
                    >
                      <div className="text-xs font-semibold text-blue-300">{item.title}</div>
                      <p className="mt-1 text-xs leading-relaxed text-slate-300">{item.prompt}</p>
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg, idx) => (
                <MessageBubble
                  key={msg.id}
                  message={msg}
                  isLatestAssistant={idx === lastAssistantIdx}
                  isStreaming={isStreaming}
                  onRegenerate={
                    idx === lastAssistantIdx && activeConversationId
                      ? () => void runStream("", true)
                      : undefined
                  }
                />
              ))
            )}
            <div ref={messagesEndRef} />
          </div>
        </main>

        {/* Composer */}
        <footer className="border-t border-[#1c2230] bg-[#0d1017] px-4 py-3.5">
          <div className="mx-auto max-w-3xl">
            {/* Scoped document chips */}
            {selectedDocs.length > 0 && (
              <div className="mb-2 flex flex-wrap items-center gap-1.5">
                {selectedDocs.map((doc) => (
                  <span
                    key={doc.id}
                    className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] text-emerald-200"
                  >
                    <FileText className="h-3 w-3" />
                    <span className="max-w-[160px] truncate">{doc.original_filename}</span>
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedDocumentIds((prev) => prev.filter((id) => id !== doc.id))
                      }
                      className="hover:text-white"
                      aria-label={`Remove ${doc.original_filename}`}
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </span>
                ))}
              </div>
            )}

            <div className="flex items-end gap-2 rounded-2xl border border-[#252e42] bg-[#131824] p-2 focus-within:border-blue-500/70">
              <input
                ref={quickFileInputRef}
                type="file"
                accept=".pdf,.docx,.txt"
                onChange={handleQuickUpload}
                className="hidden"
              />
              <button
                type="button"
                disabled={quickUploading || isStreaming}
                onClick={() => quickFileInputRef.current?.click()}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-slate-400 transition hover:bg-[#1e2638] hover:text-white disabled:opacity-50"
                title="Upload document (PDF, DOCX, TXT)"
              >
                {quickUploading ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Paperclip className="h-4 w-4" />
                )}
              </button>

              <textarea
                rows={1}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder="Message Nexus AI... (Enter to send, Shift+Enter for newline)"
                disabled={isStreaming}
                className="max-h-40 min-h-[36px] flex-1 resize-none bg-transparent py-2 text-sm text-white placeholder-slate-500 outline-none disabled:opacity-60"
              />

              {isStreaming ? (
                <button
                  type="button"
                  onClick={handleStopGeneration}
                  className="flex h-9 shrink-0 items-center gap-1.5 rounded-xl bg-red-600/90 px-3 text-xs font-medium text-white transition hover:bg-red-500"
                  title="Stop generation"
                >
                  <Square className="h-3.5 w-3.5 fill-current" />
                  <span>Stop</span>
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!input.trim()}
                  onClick={() => void runStream(input, false)}
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-blue-600 text-white transition hover:bg-blue-500 disabled:bg-[#1e2638] disabled:text-slate-500"
                  title="Send message"
                >
                  <Send className="h-4 w-4" />
                </button>
              )}
            </div>
            <p className="mt-1.5 text-center text-[11px] text-slate-500">
              Powered by LangGraph &amp; LiteLLM · Verify important information from cited sources.
            </p>
          </div>
        </footer>
      </div>

      {/* Modals */}
      <DocumentsModal
        open={docsModalOpen}
        documents={documents}
        selectedDocumentIds={selectedDocumentIds}
        onClose={() => setDocsModalOpen(false)}
        onDocumentsChanged={setDocuments}
        onToggleSelectDocument={(id) =>
          setSelectedDocumentIds((prev) =>
            prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
          )
        }
      />

      <MemoriesModal
        open={memoriesModalOpen}
        memories={memories}
        onClose={() => setMemoriesModalOpen(false)}
        onMemoriesChanged={setMemories}
      />
    </div>
  );
}
