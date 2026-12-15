"use client";

import { useState } from "react";
import { AlertCircle, Brain, Check, Pencil, Trash2, X } from "lucide-react";
import { ApiError, deleteMemory, updateMemory } from "@/lib/api";
import type { MemoryItem } from "@/lib/types";

interface MemoriesModalProps {
  open: boolean;
  memories: MemoryItem[];
  onClose: () => void;
  onMemoriesChanged: (memories: MemoryItem[]) => void;
}

function formatMemoryValue(val: unknown): string {
  if (typeof val === "string") return val;
  try {
    return JSON.stringify(val);
  } catch {
    return String(val);
  }
}

export default function MemoriesModal({
  open,
  memories,
  onClose,
  onMemoriesChanged,
}: MemoriesModalProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState("");
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const startEdit = (mem: MemoryItem) => {
    setEditingId(mem.id);
    setEditValue(formatMemoryValue(mem.value));
    setError(null);
  };

  const saveEdit = async (mem: MemoryItem) => {
    const trimmed = editValue.trim();
    if (!trimmed) return;
    setError(null);
    try {
      const updated = await updateMemory(mem.id, { value: trimmed });
      onMemoriesChanged(memories.map((m) => (m.id === mem.id ? updated : m)));
      setEditingId(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to update memory.");
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await deleteMemory(id);
      onMemoriesChanged(memories.filter((m) => m.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete memory.");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs">
      <div className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-2xl border border-[#232b3d] bg-[#121621] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#1f2636] px-5 py-4">
          <div className="flex items-center gap-2.5">
            <Brain className="h-5 w-5 text-violet-400" />
            <div>
              <h2 className="text-base font-semibold text-white">Persistent User Memory</h2>
              <p className="text-xs text-slate-400">
                Durable facts and preferences remembered across conversations. Edit or delete any entry at any time.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-[#1c2333] hover:text-white"
            aria-label="Close memories dialog"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-300">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {memories.length === 0 ? (
            <div className="py-10 text-center">
              <Brain className="mx-auto mb-2 h-8 w-8 text-slate-600" />
              <p className="text-sm text-slate-400">No long-term memories stored yet.</p>
              <p className="mt-1 text-xs text-slate-500">
                As you share preferences or durable background details in chat, Nexus AI extracts them automatically.
              </p>
            </div>
          ) : (
            memories.map((mem) => {
              const isEditing = editingId === mem.id;
              return (
                <div
                  key={mem.id}
                  className="rounded-xl border border-[#20283a] bg-[#0f131d] px-4 py-3"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-md bg-violet-500/15 px-2 py-0.5 text-[11px] font-medium text-violet-300 border border-violet-500/20">
                          {mem.category}
                        </span>
                        <span className="font-mono text-xs text-slate-300">{mem.key}</span>
                        <span className="text-[11px] text-slate-500">
                          confidence {Math.round(mem.confidence * 100)}%
                        </span>
                      </div>

                      {isEditing ? (
                        <div className="mt-2 flex items-center gap-2">
                          <input
                            autoFocus
                            value={editValue}
                            onChange={(e) => setEditValue(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") void saveEdit(mem);
                              if (e.key === "Escape") setEditingId(null);
                            }}
                            className="flex-1 rounded-lg border border-blue-500 bg-[#0b0d12] px-3 py-1.5 text-sm text-white outline-none"
                          />
                          <button
                            type="button"
                            onClick={() => void saveEdit(mem)}
                            className="rounded-lg bg-emerald-600 p-1.5 text-white hover:bg-emerald-500"
                            title="Save"
                          >
                            <Check className="h-4 w-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            className="rounded-lg bg-[#1d2538] p-1.5 text-slate-300 hover:text-white"
                            title="Cancel"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </div>
                      ) : (
                        <p className="mt-1.5 text-sm text-slate-100 break-words">
                          {formatMemoryValue(mem.value)}
                        </p>
                      )}
                    </div>

                    {!isEditing && (
                      <div className="flex shrink-0 items-center gap-1">
                        <button
                          type="button"
                          onClick={() => startEdit(mem)}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-[#1e2638] hover:text-white"
                          title="Edit memory"
                        >
                          <Pencil className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDelete(mem.id)}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-red-500/20 hover:text-red-300"
                          title="Delete memory"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
