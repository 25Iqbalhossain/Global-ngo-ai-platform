import { API_BASE_URL } from "../config/env";
import type {
  AgentInfo, AnalyticsGroup, ChatResponse, ConversationDetail, ConversationSummary, HealthResponse,
  Me, ParsePreview, Report, ReportLang, StreamEvent, SystemInfo, UserRow,
} from "../types/api";
import { getAccessToken, httpClient, notifyUnauthorized } from "./httpClient";

export const getMe = async () => (await httpClient.get<Me>("/auth/me")).data;
export const getAgents = async () => (await httpClient.get<{ agents: AgentInfo[] }>("/agents")).data.agents;
export const patchAgent = async (id: string, enabled: boolean) =>
  (await httpClient.patch<AgentInfo>(`/agents/${encodeURIComponent(id)}`, { enabled })).data;

export const listConversations = async (q?: string) =>
  (await httpClient.get<{ conversations: ConversationSummary[] }>("/conversations", { params: { q: q || undefined, limit: 100 } }))
    .data.conversations;
export const getConversation = async (id: string) =>
  (await httpClient.get<ConversationDetail>(`/conversations/${encodeURIComponent(id)}`)).data;
export const renameConversation = async (id: string, title: string) =>
  (await httpClient.patch<ConversationSummary>(`/conversations/${encodeURIComponent(id)}`, { title })).data;
export const deleteConversation = async (id: string) => {
  await httpClient.delete(`/conversations/${encodeURIComponent(id)}`);
};

export const getExamples = async () =>
  (await httpClient.get<AnalyticsGroup[]>("/analytics/examples", { params: { grouped: true } })).data;
export const parseQuestion = async (text: string, lang: ReportLang, signal?: AbortSignal) =>
  (await httpClient.post<ParsePreview>("/analytics/parse", { text, lang }, { signal })).data;
export const buildReport = async (text: string, lang: ReportLang, signal?: AbortSignal) =>
  (await httpClient.post<Report>("/analytics/report", { text, lang }, { signal })).data;

export const getHealth = async () => (await httpClient.get<HealthResponse>("/health")).data;
export const getSystemInfo = async () => (await httpClient.get<SystemInfo>("/system/info")).data;

export const listUsers = async () => (await httpClient.get<{ users: UserRow[] }>("/users")).data.users;
export const createUser = async (u: { username: string; password: string; role: string }) =>
  (await httpClient.post("/users", u)).data;
export const patchUser = async (username: string, body: { role?: string; password?: string }) =>
  (await httpClient.patch(`/users/${encodeURIComponent(username)}`, body)).data;
export const deleteUser = async (username: string) => {
  await httpClient.delete(`/users/${encodeURIComponent(username)}`);
};

/* ---------------- streaming chat (NDJSON over fetch) ---------------- */
export interface ChatArgs {
  agentId: string;
  message: string;
  conversationId?: string | null;
  reportLang?: ReportLang | null;
}

export class StreamError extends Error {
  status: number | null;
  constructor(message: string, status: number | null) {
    super(message);
    this.status = status;
  }
}

export async function streamChat(args: ChatArgs, onEvent: (e: StreamEvent) => void, signal?: AbortSignal): Promise<void> {
  const token = getAccessToken();
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}/agents/${encodeURIComponent(args.agentId)}/chat/stream`, {
      method: "POST",
      signal,
      headers: { "Content-Type": "application/json", Accept: "application/x-ndjson", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify({
        message: args.message,
        conversation_id: args.conversationId || undefined,
        report_lang: args.reportLang || undefined,
      }),
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new StreamError("Cannot reach the server. Check your connection and that the API is running.", null);
  }
  if (!res.ok) {
    if (res.status === 401) notifyUnauthorized();
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : j.message || detail;
    } catch { /* not json */ }
    throw new StreamError(detail, res.status);
  }
  if (!res.body) throw new StreamError("The server returned an empty stream.", res.status);
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  const flush = (line: string) => {
    if (!line.trim()) return;
    try { onEvent(JSON.parse(line) as StreamEvent); } catch { /* skip malformed line */ }
  };
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n")) >= 0) {
      flush(buf.slice(0, i));
      buf = buf.slice(i + 1);
    }
  }
  flush(buf);
}

export type { ChatResponse };

/* friendly message for any error */
export function errorMessage(e: unknown): string {
  const status = (e as { status?: number | null })?.status ?? null;
  const msg = e instanceof Error ? e.message : "Something went wrong.";
  const net = (e as { isNetworkError?: boolean })?.isNetworkError;
  if (net) return "Cannot reach the server. Check your connection and that the API is running.";
  if (status === 403) return `Not allowed: ${msg}`;
  if (status === 409) return `Conflict: ${msg}`;
  if (status === 503) return `Service unavailable: ${msg}. The agent or its backing service may be disabled or still starting.`;
  if (status === 429) return `Too many requests: ${msg}`;
  return msg;
}
