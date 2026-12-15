"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  FileText,
  Loader2,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { ApiError, deleteDocument, listDocuments, uploadDocument } from "@/lib/api";
import type { DocumentItem } from "@/lib/types";

interface DocumentsModalProps {
  open: boolean;
  documents: DocumentItem[];
  selectedDocumentIds: string[];
  onClose: () => void;
  onDocumentsChanged: (docs: DocumentItem[]) => void;
  onToggleSelectDocument: (id: string) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function DocumentsModal({
  open,
  documents,
  selectedDocumentIds,
  onClose,
  onDocumentsChanged,
  onToggleSelectDocument,
}: DocumentsModalProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Poll while any document is pending or processing
  useEffect(() => {
    if (!open) return;
    const hasPending = documents.some(
      (d) => d.status === "pending" || d.status === "processing",
    );
    if (!hasPending) return;

    const timer = setInterval(async () => {
      try {
        const refreshed = await listDocuments();
        onDocumentsChanged(refreshed);
      } catch {
        // ignore transient poll failures
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [open, documents, onDocumentsChanged]);

  if (!open) return null;

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setNotice(null);
    setUploading(true);
    try {
      const res = await uploadDocument(file);
      const refreshed = await listDocuments();
      onDocumentsChanged(refreshed);
      setNotice(
        res.duplicate
          ? `"${file.name}" was already uploaded.`
          : `"${file.name}" uploaded and queued for ingestion.`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to upload document.");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await deleteDocument(id);
      onDocumentsChanged(documents.filter((d) => d.id !== id));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to delete document.");
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-xs">
      <div className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-2xl border border-[#232b3d] bg-[#121621] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#1f2636] px-5 py-4">
          <div className="flex items-center gap-2.5">
            <FileText className="h-5 w-5 text-emerald-400" />
            <div>
              <h2 className="text-base font-semibold text-white">Uploaded Documents (RAG)</h2>
              <p className="text-xs text-slate-400">
                Upload PDF, DOCX, or TXT files. Check documents to scope chat search, or leave unchecked to search all.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-[#1c2333] hover:text-white"
            aria-label="Close documents dialog"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {/* Upload trigger */}
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[#2d384f] bg-[#0e121b] p-5 text-center">
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt"
              onChange={handleFileChange}
              className="hidden"
            />
            <Upload className="mb-2 h-6 w-6 text-slate-400" />
            <p className="text-sm text-slate-200">Upload a document for semantic search</p>
            <p className="mt-0.5 text-xs text-slate-500">Supported: PDF, DOCX, TXT (max 20 MB)</p>
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
              className="mt-3 inline-flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-xs font-medium text-white transition hover:bg-blue-500 disabled:opacity-60"
            >
              {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
              {uploading ? "Uploading..." : "Choose File"}
            </button>
          </div>

          {error && (
            <div className="flex items-start gap-2 rounded-lg border border-red-500/30 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-300">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {notice && (
            <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2 text-xs text-emerald-300">
              {notice}
            </div>
          )}

          {/* Documents list */}
          {documents.length === 0 ? (
            <p className="py-6 text-center text-sm text-slate-500">
              No documents uploaded yet.
            </p>
          ) : (
            <div className="space-y-2">
              {documents.map((doc) => {
                const isSelected = selectedDocumentIds.includes(doc.id);
                return (
                  <div
                    key={doc.id}
                    className="flex items-center justify-between gap-3 rounded-xl border border-[#20283a] bg-[#0f131d] px-3.5 py-3"
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <input
                        type="checkbox"
                        checked={isSelected}
                        disabled={doc.status !== "completed"}
                        onChange={() => onToggleSelectDocument(doc.id)}
                        className="h-4 w-4 rounded border-slate-600 bg-[#0b0d12] accent-blue-500"
                        title="Scope chat retrieval to this document"
                      />
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-slate-100">
                          {doc.original_filename}
                        </p>
                        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
                          <span>{formatBytes(doc.file_size)}</span>
                          {doc.status === "completed" && (
                            <span className="inline-flex items-center gap-1 text-emerald-400">
                              <CheckCircle2 className="h-3 w-3" />
                              Ready · {doc.chunk_count} chunks
                              {doc.page_count ? ` · ${doc.page_count}p` : ""}
                            </span>
                          )}
                          {(doc.status === "pending" || doc.status === "processing") && (
                            <span className="inline-flex items-center gap-1 text-blue-400">
                              <Clock className="h-3 w-3 animate-pulse" />
                              {doc.status === "pending" ? "Queued" : "Processing..."}
                            </span>
                          )}
                          {doc.status === "failed" && (
                            <span className="inline-flex items-center gap-1 text-red-400">
                              <AlertCircle className="h-3 w-3" />
                              Failed{doc.error_message ? `: ${doc.error_message}` : ""}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => void handleDelete(doc.id)}
                      className="rounded-lg p-1.5 text-slate-400 transition hover:bg-red-500/20 hover:text-red-300"
                      title="Delete document"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
