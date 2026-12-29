// Cliente da API (/api/v1). Os tipos espelham src/tracker/api/models.py.
// A chave fica no localStorage e vai no cabeçalho X-API-Key; 401 leva para a tela da chave.

const KEY_STORAGE = "tracker_api_key";
const BASE = "/api/v1";

export const getKey = () => localStorage.getItem(KEY_STORAGE) ?? "";
export const setKey = (key: string) => localStorage.setItem(KEY_STORAGE, key.trim());

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<{ data: T; status: number }> {
  const res = await fetch(BASE + path, {
    method,
    headers: { "X-API-Key": getKey(), ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const detail = data?.detail;
    const message = Array.isArray(detail) ? detail.map((d: { msg: string }) => d.msg).join("; ") : detail;
    throw new ApiError(res.status, message || `erro ${res.status}`);
  }
  return { data: data as T, status: res.status };
}

export type Category = "oficial" | "rumor" | "bastidores" | "patch_notes" | "andamento" | "polemica" | "misc";
export const CATEGORIES: Category[] = ["oficial", "rumor", "bastidores", "patch_notes", "andamento", "polemica", "misc"];
export type FeedbackKind = "util" | "repetida" | "irrelevante" | "categoria_errada";

export interface Topic {
  slug: string;
  name: string;
  active: boolean;
  entities: string[];
  exclusions: string[];
  interests: string[];
  spec_approved: boolean;
  queries: { edition: string; term: string }[];
  deliveries: number;
  last_delivery_day: string | null;
}

export interface Delivery {
  delivery_id: number;
  topic: string;
  topic_name: string;
  day: string;
  story_id: number | null;
  headline: string;
  summary: string;
  category: string;
  novelty: string;
  importance: "alta" | "media" | "baixa";
  confidence: number;
  verified: boolean;
  created_at: string;
  facts: { text: string; quote: string; status: string; article_id: number | null }[];
  sources: { article_id: number; source: string | null; title: string; url: string; language: string | null }[];
  feedback: { kind: string; category_suggested: string | null; note: string | null; created_at: string }[];
}

export interface DigestBlock {
  topic: string;
  topic_name: string;
  run: { stories: number; delivered: number; hidden: Record<string, number>; errors: string[]; warnings: string[] } | null;
  deliveries: Delivery[];
}

export type ConversationStatus = "question" | "confirm" | "saved" | "cancelled" | "gave_up";

export interface Spec {
  slug: string;
  name: string;
  entities: string[];
  exclusions: string[];
  interests: string[];
  queries: { edition: string; term: string }[];
  exclude_terms: string[];
}

export interface Conversation {
  conversation_id: string;
  status: ConversationStatus;
  text: string;
  spec: Spec | null;
  turns: number;
  max_turns: number;
  topic: string | null;
  job_id: number | null;
}

export interface Job {
  job_id: number;
  kind: string;
  topic_id: number | null;
  params: Record<string, unknown>;
  status: "queued" | "running" | "done" | "failed" | "dead";
  step: string | null;
  progress: Record<string, unknown>;
  error: string | null;
  attempts: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  not_before: string | null;
}

export const api = {
  topics: () => call<Topic[]>("GET", "/topics").then((r) => r.data),
  setActive: (slug: string, active: boolean) => call<Topic>("PATCH", `/topics/${slug}`, { active }).then((r) => r.data),
  deleteTopic: (slug: string) =>
    call<{ slug: string; deleted: Record<string, number> }>("DELETE", `/topics/${slug}?confirm=${encodeURIComponent(slug)}`)
      .then((r) => r.data),
  timeline: (slug: string) => call<Delivery[]>("GET", `/topics/${slug}/timeline`).then((r) => r.data),
  digest: (day: string) => call<DigestBlock[]>("GET", `/digest?day=${day}`).then((r) => r.data),
  feedback: (delivery_id: number, kind: FeedbackKind, category_suggested?: Category, note?: string) =>
    call("POST", "/feedback", { delivery_id, kind, category_suggested: category_suggested ?? null, note: note || null }),
  startConversation: (request: string) => call<Conversation>("POST", "/conversations", { request }).then((r) => r.data),
  reply: (id: string, text: string) => call<Conversation>("POST", `/conversations/${id}/reply`, { text }).then((r) => r.data),
  jobs: () => call<Job[]>("GET", "/jobs").then((r) => r.data),
  job: (id: number) => call<Job>("GET", `/jobs/${id}`).then((r) => r.data),
};

export const today = () => new Date().toLocaleDateString("sv-SE"); // AAAA-MM-DD no fuso local
// O último dia que a rodada das 7h fecha: ontem, em UTC (os dias do sistema são UTC).
export const lastClosedDay = () => new Date(Date.now() - 86_400_000).toISOString().slice(0, 10);
