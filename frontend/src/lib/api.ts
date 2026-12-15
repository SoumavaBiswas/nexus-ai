import type {
  AuthResponse,
  ConversationDetail,
  ConversationSummary,
  DocumentItem,
  MemoryItem,
  ModelInfo,
  StreamHandlers,
  User,
} from "./types";

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
const TOKEN_STORAGE_KEY = "nexus_ai_access_token";

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(message: string, status: number, code = "api_error") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const authToken = token !== undefined ? token : getStoredToken();
  const headers = new Headers(options.headers);
  if (authToken) {
    headers.set("Authorization", `Bearer ${authToken}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}/api/v1${path}`, {
    ...options,
    headers,
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const text = await res.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }

  if (!res.ok) {
    const errObj =
      parsed && typeof parsed === "object" && "error" in parsed
        ? (parsed as { error?: { message?: string; code?: string } }).error
        : null;
    throw new ApiError(
      errObj?.message || `Request failed with status ${res.status}`,
      res.status,
      errObj?.code || "request_failed",
    );
  }

  return parsed as T;
}

// --- Auth ---

export async function registerUser(
  email: string,
  password: string,
  fullName?: string,
): Promise<AuthResponse> {
  return apiRequest<AuthResponse>(
    "/auth/register",
    {
      method: "POST",
      body: JSON.stringify({ email, password, full_name: fullName || undefined }),
    },
    null,
  );
}

export async function loginUser(email: string, password: string): Promise<AuthResponse> {
  return apiRequest<AuthResponse>(
    "/auth/login",
    {
      method: "POST",
      body: JSON.stringify({ email, password }),
    },
    null,
  );
}

export async function fetchCurrentUser(): Promise<User> {
  return apiRequest<User>("/auth/me");
}

// --- Models ---

export async function fetchModels(): Promise<ModelInfo[]> {
  const res = await apiRequest<{ models: ModelInfo[] }>("/models");
  return res.models;
}

// --- Conversations ---

export async function listConversations(): Promise<ConversationSummary[]> {
  const res = await apiRequest<{ conversations: ConversationSummary[] }>("/conversations");
  return res.conversations;
}

export async function createConversation(
  title?: string,
  modelAlias?: string,
): Promise<ConversationSummary> {
  return apiRequest<ConversationSummary>("/conversations", {
    method: "POST",
    body: JSON.stringify({ title, model_alias: modelAlias }),
  });
}

export async function getConversation(conversationId: string): Promise<ConversationDetail> {
  return apiRequest<ConversationDetail>(`/conversations/${conversationId}`);
}

export async function updateConversation(
  conversationId: string,
  payload: { title?: string; model_alias?: string },
): Promise<ConversationSummary> {
  return apiRequest<ConversationSummary>(`/conversations/${conversationId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function deleteConversation(conversationId: string): Promise<void> {
  return apiRequest<void>(`/conversations/${conversationId}`, {
    method: "DELETE",
  });
}

// --- Documents ---

export async function listDocuments(): Promise<DocumentItem[]> {
  const res = await apiRequest<{ documents: DocumentItem[] }>("/documents");
  return res.documents;
}

export async function uploadDocument(
  file: File,
): Promise<{ document: DocumentItem; duplicate: boolean }> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<{ document: DocumentItem; duplicate: boolean }>("/documents/upload", {
    method: "POST",
    body: formData,
  });
}

export async function deleteDocument(documentId: string): Promise<void> {
  return apiRequest<void>(`/documents/${documentId}`, {
    method: "DELETE",
  });
}

// --- Memories ---

export async function listMemories(category?: string): Promise<MemoryItem[]> {
  const qs = category ? `?category=${encodeURIComponent(category)}` : "";
  const res = await apiRequest<{ memories: MemoryItem[] }>(`/memories${qs}`);
  return res.memories;
}

export async function updateMemory(
  memoryId: string,
  payload: { category?: string; key?: string; value?: unknown; confidence?: number },
): Promise<MemoryItem> {
  return apiRequest<MemoryItem>(`/memories/${memoryId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function deleteMemory(memoryId: string): Promise<void> {
  return apiRequest<void>(`/memories/${memoryId}`, {
    method: "DELETE",
  });
}

// --- SSE Chat Streaming ---

export async function streamChatTurn(
  payload: {
    conversation_id?: string | null;
    message: string;
    model_alias?: string;
    regenerate?: boolean;
    document_ids?: string[];
  },
  handlers: StreamHandlers,
  signal: AbortSignal,
): Promise<void> {
  const token = getStoredToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const response = await fetch(`${API_BASE}/api/v1/chat/stream`, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
    signal,
  });

  if (!response.ok) {
    let message = `Chat request failed (${response.status})`;
    let code = "chat_error";
    try {
      const errJson = await response.json();
      if (errJson?.error?.message) {
        message = errJson.error.message;
        code = errJson.error.code || code;
      }
    } catch {
      // ignore non-json
    }
    throw new ApiError(message, response.status, code);
  }

  if (!response.body) {
    throw new ApiError("Server returned an empty stream.", 500, "empty_stream");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatchBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = "message";
    const dataLines: string[] = [];

    for (const line of lines) {
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }

    if (dataLines.length === 0) return;
    let data: unknown;
    try {
      data = JSON.parse(dataLines.join("\n"));
    } catch {
      return;
    }

    switch (eventName) {
      case "message_start":
        handlers.onMessageStart?.(data as Parameters<NonNullable<StreamHandlers["onMessageStart"]>>[0]);
        break;
      case "text_delta":
        handlers.onTextDelta?.((data as { delta?: string }).delta || "");
        break;
      case "tool_start":
        handlers.onToolStart?.(data as Parameters<NonNullable<StreamHandlers["onToolStart"]>>[0]);
        break;
      case "tool_result":
        handlers.onToolResult?.(data as Parameters<NonNullable<StreamHandlers["onToolResult"]>>[0]);
        break;
      case "citation":
        handlers.onCitation?.(data as Parameters<NonNullable<StreamHandlers["onCitation"]>>[0]);
        break;
      case "completion":
        handlers.onCompletion?.(data as Parameters<NonNullable<StreamHandlers["onCompletion"]>>[0]);
        break;
      case "error":
        handlers.onError?.(data as { code: string; message: string });
        break;
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    // Append first, then normalize CRLF (\r\n) from sse-starlette to LF (\n)
    // so split \r / \n across TCP chunks never produces a double newline
    buffer = (buffer + decoder.decode(value, { stream: true })).replace(/\r\n/g, "\n");

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary).trim();
      buffer = buffer.slice(boundary + 2);
      if (block) dispatchBlock(block);
      boundary = buffer.indexOf("\n\n");
    }
  }

  const trailing = buffer.replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim();
  if (trailing) {
    for (const block of trailing.split("\n\n")) {
      if (block.trim()) dispatchBlock(block.trim());
    }
  }
}
