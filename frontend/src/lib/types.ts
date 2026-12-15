export interface User {
  id: string;
  email: string;
  full_name: string | null;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface ModelInfo {
  alias: string;
  display_name: string;
  description: string;
  supports_tools: boolean;
  supports_streaming: boolean;
  is_default: boolean;
}

export interface ToolCallActivity {
  call_id: string;
  tool_name: string;
  arguments?: Record<string, unknown>;
  status: "running" | "success" | "error";
  summary?: string;
  duration_ms?: number;
}

export interface Citation {
  index: number;
  source_type: "web" | "document";
  title: string;
  url?: string | null;
  document_id?: string | null;
  filename?: string | null;
  page_number?: number | null;
  snippet?: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system" | "tool";
  content: string;
  sequence_number: number;
  tool_calls: ToolCallActivity[];
  citations: Citation[];
  created_at: string;
  isStreaming?: boolean;
}

export interface ConversationSummary {
  id: string;
  title: string;
  model_alias: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail extends ConversationSummary {
  messages: ChatMessage[];
}

export interface DocumentItem {
  id: string;
  original_filename: string;
  content_type: string;
  file_size: number;
  status: "pending" | "processing" | "completed" | "failed";
  chunk_count: number;
  page_count: number | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface MemoryItem {
  id: string;
  category: string;
  key: string;
  value: unknown;
  confidence: number;
  source_conversation_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface StreamHandlers {
  onMessageStart?: (data: {
    conversation_id: string;
    user_message_id: string;
    model_alias: string;
    title: string;
  }) => void;
  onTextDelta?: (delta: string) => void;
  onToolStart?: (data: {
    call_id: string;
    tool_name: string;
    arguments: Record<string, unknown>;
  }) => void;
  onToolResult?: (data: {
    call_id: string;
    tool_name: string;
    status: "success" | "error";
    summary: string;
    duration_ms?: number;
  }) => void;
  onCitation?: (citation: Citation) => void;
  onCompletion?: (data: {
    conversation_id: string;
    message_id: string | null;
    content: string;
    model_alias: string;
    citations: Citation[];
    tool_calls: ToolCallActivity[];
  }) => void;
  onError?: (error: { code: string; message: string }) => void;
}
