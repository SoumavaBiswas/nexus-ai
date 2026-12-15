"use client";

import { useState } from "react";
import {
  Brain,
  Check,
  FileText,
  LogOut,
  MessageSquare,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import type { ConversationSummary, User } from "@/lib/types";

interface SidebarProps {
  user: User;
  conversations: ConversationSummary[];
  activeConversationId: string | null;
  documentCount: number;
  memoryCount: number;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onNewChat: () => void;
  onSelectConversation: (id: string) => void;
  onRenameConversation: (id: string, newTitle: string) => Promise<void>;
  onDeleteConversation: (id: string) => Promise<void>;
  onOpenDocuments: () => void;
  onOpenMemories: () => void;
  onLogout: () => void;
}

export default function Sidebar({
  user,
  conversations,
  activeConversationId,
  documentCount,
  memoryCount,
  mobileOpen,
  onCloseMobile,
  onNewChat,
  onSelectConversation,
  onRenameConversation,
  onDeleteConversation,
  onOpenDocuments,
  onOpenMemories,
  onLogout,
}: SidebarProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");

  const startEdit = (conv: ConversationSummary) => {
    setEditingId(conv.id);
    setEditTitle(conv.title);
  };

  const commitEdit = async (id: string) => {
    const trimmed = editTitle.trim();
    setEditingId(null);
    if (trimmed) {
      await onRenameConversation(id, trimmed);
    }
  };

  const content = (
    <div className="flex h-full w-72 flex-col border-r border-[#1c2230] bg-[#0e1118]">
      {/* Brand header */}
      <div className="flex items-center justify-between border-b border-[#1c2230] px-4 py-3.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-blue-600/20 text-blue-400 border border-blue-500/30">
            <Sparkles className="h-4 w-4" />
          </div>
          <span className="font-semibold tracking-tight text-white">Nexus AI</span>
        </div>
        <button
          type="button"
          onClick={onCloseMobile}
          className="rounded-lg p-1 text-slate-400 hover:bg-[#1a2030] hover:text-white lg:hidden"
          aria-label="Close sidebar"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* New Chat button */}
      <div className="p-3">
        <button
          type="button"
          onClick={() => {
            onNewChat();
            onCloseMobile();
          }}
          className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#2a3449] bg-[#161c2a] px-3.5 py-2.5 text-sm font-medium text-white transition hover:bg-[#1d2538]"
        >
          <Plus className="h-4 w-4" />
          <span>New Conversation</span>
        </button>
      </div>

      {/* Conversation list */}
      <div className="flex-1 overflow-y-auto px-2.5 pb-3">
        <div className="mb-1.5 px-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          Conversations
        </div>
        {conversations.length === 0 ? (
          <p className="px-2 py-4 text-xs text-slate-500">
            No conversations yet. Start chatting to save your history.
          </p>
        ) : (
          <div className="space-y-1">
            {conversations.map((conv) => {
              const isActive = conv.id === activeConversationId;
              const isEditing = conv.id === editingId;
              return (
                <div
                  key={conv.id}
                  className={`group flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-sm transition ${
                    isActive
                      ? "bg-[#1b2234] text-white"
                      : "text-slate-300 hover:bg-[#151a27] hover:text-white"
                  }`}
                >
                  <MessageSquare className="h-4 w-4 shrink-0 text-slate-400" />
                  {isEditing ? (
                    <div className="flex flex-1 items-center gap-1 min-w-0">
                      <input
                        autoFocus
                        value={editTitle}
                        onChange={(e) => setEditTitle(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") void commitEdit(conv.id);
                          if (e.key === "Escape") setEditingId(null);
                        }}
                        className="w-full rounded border border-blue-500 bg-[#0b0d12] px-1.5 py-0.5 text-xs text-white outline-none"
                      />
                      <button
                        type="button"
                        onClick={() => void commitEdit(conv.id)}
                        className="p-0.5 text-emerald-400 hover:text-emerald-300"
                        aria-label="Save title"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          onSelectConversation(conv.id);
                          onCloseMobile();
                        }}
                        className="flex-1 truncate text-left text-xs font-medium"
                        title={conv.title}
                      >
                        {conv.title}
                      </button>
                      <div className="flex shrink-0 items-center gap-0.5 opacity-0 transition group-hover:opacity-100 focus-within:opacity-100">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            startEdit(conv);
                          }}
                          className="rounded p-1 text-slate-400 hover:bg-[#252f45] hover:text-white"
                          title="Rename conversation"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            void onDeleteConversation(conv.id);
                          }}
                          className="rounded p-1 text-slate-400 hover:bg-red-500/20 hover:text-red-300"
                          title="Delete conversation"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Knowledge & Memory controls */}
      <div className="border-t border-[#1c2230] p-2.5 space-y-1">
        <button
          type="button"
          onClick={() => {
            onOpenDocuments();
            onCloseMobile();
          }}
          className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-[#161c2a] hover:text-white"
        >
          <span className="flex items-center gap-2">
            <FileText className="h-4 w-4 text-emerald-400" />
            Documents (RAG)
          </span>
          <span className="rounded-full bg-[#1e2638] px-2 py-0.5 text-[11px] text-slate-300">
            {documentCount}
          </span>
        </button>

        <button
          type="button"
          onClick={() => {
            onOpenMemories();
            onCloseMobile();
          }}
          className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-[#161c2a] hover:text-white"
        >
          <span className="flex items-center gap-2">
            <Brain className="h-4 w-4 text-violet-400" />
            User Memory
          </span>
          <span className="rounded-full bg-[#1e2638] px-2 py-0.5 text-[11px] text-slate-300">
            {memoryCount}
          </span>
        </button>
      </div>

      {/* User account footer */}
      <div className="flex items-center justify-between border-t border-[#1c2230] px-3.5 py-3">
        <div className="min-w-0">
          <p className="truncate text-xs font-medium text-white">
            {user.full_name || user.email.split("@")[0]}
          </p>
          <p className="truncate text-[11px] text-slate-400">{user.email}</p>
        </div>
        <button
          type="button"
          onClick={onLogout}
          className="rounded-lg p-1.5 text-slate-400 transition hover:bg-[#1c2230] hover:text-white"
          title="Sign out"
        >
          <LogOut className="h-4 w-4" />
        </button>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside className="hidden lg:block lg:shrink-0">{content}</aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-xs"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <div className="relative z-10 flex h-full">{content}</div>
        </div>
      )}
    </>
  );
}
