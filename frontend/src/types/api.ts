export type AgentId = "ngo" | "knowledge" | "analytics" | "web" | (string & {});
export type ReportLang = "bn" | "en";

export interface Me { tenant_id?: number; tenant_role?: string;
  username: string;
  role: "admin" | "analyst" | "user" | string;
  permissions: string[];
}

export interface AgentInfo {
  id: AgentId;
  name: string;
  description: string;
  capabilities: string[];
  example_prompts: string[];
  permission: string;
  card: boolean;
  can_disable: boolean;
  supports_stream: boolean;
  enabled: boolean;
  permitted: boolean;
  status: "ok" | "degraded" | "down" | "disabled" | string;
  health: { status: string; error?: string; [k: string]: unknown };
}

export interface Source {
  type: "document" | "web" | "database";
  title: string;
  url?: string | null;
  snippet?: string | null;
  agent?: string | null;
}

export interface Routing {
  strategy: "explicit" | "auto";
  intent: string;
  confidence: number;
  reasons: string[];
  agents_invoked: string[];
  chain?: string | null;
  denied?: boolean;
}

/* ---------- analytics report (Composer) ---------- */
export interface Kpi { label: string; value: string; unit?: string; hero?: boolean }
export interface Insight { severity: string; html: string; add?: string }
export interface EchoToken { start: number; end: number; kind: string; text: string }
export interface Chip { kind: string; label: string; value: string }
export interface Measure { label: string; money?: boolean }
export interface GroupRow { label: string; values: number[]; display: string[]; share: number; partial?: boolean }
export interface GroupBody {
  type: "group"; group_label: string; measures: Measure[]; rows: GroupRow[];
  show_share?: boolean; grain?: string | null;
}
export interface PivotBody {
  type: "pivot"; row_label: string; col_label: string; measure: string; cols: string[];
  rows: { label: string; cells: { d: string; heat: number }[]; total: string }[]; truncated?: boolean;
}
export interface ListCol { label: string; numeric?: boolean }
export interface ListBody { type: "list"; columns: ListCol[]; rows: string[][]; total: number }
export interface GListBody {
  type: "glist"; columns: ListCol[]; total: number; unit?: string;
  groups: { header: string; count: number; rows: string[][] }[];
}
export type SimpleBody = GroupBody | PivotBody | ListBody;
export interface OverviewBody {
  type: "overview";
  sections: { title: string; subtitle: string; meta?: string; question: string; more: number; body: SimpleBody }[];
}
export type ReportBody = GroupBody | PivotBody | ListBody | GListBody | OverviewBody;

export interface Report {
  text: string; lang: string; title: string; meta: string;
  notice?: string | null; error?: string | null; engine?: string; llm_available?: boolean;
  kpis: Kpi[]; narrative: string; insights: Insight[]; body: ReportBody;
  echo?: EchoToken[]; chips?: Chip[]; spec?: { unknown_words?: string[] };
  interpreted_as?: string; sql?: unknown;
}

export interface ParsePreview {
  text: string; echo: EchoToken[]; chips: Chip[]; spec: { unknown_words: string[] };
}

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  status: "ok" | "error";
  agent_id: string;
  requested_agent: string;
  routing: Routing;
  answer: string;
  language: string;
  sources: Source[];
  analytics?: Report | null;
  web?: Record<string, unknown> | null;
  warnings: string[];
  timings_ms?: Record<string, unknown>;
}

export type StreamEvent =
  | { type: "start"; conversation_id: string }
  | ({ type: "routing" } & Routing)
  | { type: "chunk"; text: string; agent_id?: string }
  | { type: "done"; response: ChatResponse }
  | { type: "error"; message: string };

export interface ConversationSummary {
  id: string; username: string; title: string; agent_id?: string | null;
  created_at: string; updated_at: string; message_count?: number;
}
export interface StoredMessage {
  id: string; conversation_id: string; role: "user" | "assistant"; content: string;
  agent_id?: string | null; language?: string | null; created_at: string;
  payload?: {
    routing?: Routing; sources?: Source[]; analytics?: Report | null; web?: Record<string, unknown> | null;
    warnings?: string[]; timings_ms?: Record<string, unknown>; status?: string;
  } | null;
}
export interface ConversationDetail extends ConversationSummary { messages: StoredMessage[] }

export interface AnalyticsGroup { id: string; label: string; label_en: string; items: string[] }

export interface HealthResponse {
  status: string; version?: string; total_vectors?: number;
  subsystems: Record<string, { status: string; error?: string; [k: string]: unknown }>;
}
export interface SystemInfo {
  platform: string; version: string; environment: string;
  features: Record<string, unknown>;
  analytics: { dialect?: string | null; max_rows?: number | null; llm_fallback_enabled?: boolean };
  languages: string[]; roles: string[];
}
export interface UserRow { username: string; role: string; [k: string]: unknown }
