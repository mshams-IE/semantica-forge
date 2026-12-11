// A small typed client for the Semantic Forge API. Errors carry the HTTP status so pages
// can show the right state (403 = permission denied, 401 = signed out, 5xx = service error).

export class ApiError extends Error {
  constructor(public status: number, message: string, public requestId?: string) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    credentials: "same-origin",
  });
  const rid = res.headers.get("X-Request-ID") ?? undefined;
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail ?? data);
    } catch { /* not JSON */ }
    throw new ApiError(res.status, detail, rid);
  }
  return (await res.json()) as T;
}

export const api = {
  get: <T,>(p: string) => request<T>("GET", p),
  post: <T,>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  put: <T,>(p: string, b: unknown) => request<T>("PUT", p, b),
  del: <T,>(p: string) => request<T>("DELETE", p),
};

// ---------------------------------------------------------------- types
export interface Me { username: string; roles: string[]; role_labels: Record<string, string>; auth_method: string; mode: "demo" | "enterprise"; }

export interface ConfigField {
  key: string; section: string; label: string; kind: string; options: string[]; help: string; placeholder: string;
  restart: boolean; min: number | null; max: number | null; locked: boolean; source: string;
  value?: unknown; set?: boolean; fingerprint?: string | null;
}
export interface ConfigView {
  sections: { id: string; label: string; description: string }[];
  fields: ConfigField[]; profile: string | null; precedence: string[];
  secrets_available: boolean; secret_key_source: string;
  runtime?: { error: string | null }; changed?: string[]; restart_required?: string[];
}
export interface Check { id: string; label: string; status: "ok" | "warning" | "failed" | "skipped"; detail: string; hint: string; ms: number | null; data: Record<string, unknown>; }
export interface CheckResult { status: "ok" | "warning" | "failed"; checks: Check[]; }

export interface ModelSummary {
  id: string; name: string; status: string; description: string; updated_at: string; data_sources: string[]; revisions: number;
  latest_revision?: { id: string; published_at: string; published_by: string | null; ossie_version: string | null };
  counts?: { datasets: number; facts: number; fields: number; described_fields: number; relationships: number; metrics: number; synonyms: number };
  error?: string;
}
export interface AuditEntry { id: number; at: string; actor: string; action: string; target: string | null; outcome: string; details: Record<string, unknown>; }
export interface JobSummary { id: string; kind: string; status: string; stage: string | null; progress: number; params: Record<string, unknown>; result: Record<string, unknown>; error: string | null; created_by: string; created_at: string; events?: { at: string; level: string; message: string }[]; }
export interface Overview {
  mode: string; available: boolean; error?: string; helios_error: string | null;
  data_sources: { id: string; name: string; engine: string; connection: string; demo: boolean }[];
  models: ModelSummary[];
  totals: { datasets: number; facts: number; fields: number; described_fields: number; relationships: number; metrics: number; synonyms: number; published_models: number; models: number; revisions: number };
  semantic_coverage: number | null;
  jobs: JobSummary[]; exceptions: AuditEntry[]; activity: AuditEntry[];
  query_stats: { total: number; denied: number; errors: number };
}
export interface SetupStatus {
  mode: string; needs_setup: boolean; workbench_detected: boolean; profile: string | null; secrets_available: boolean; helios_error: string | null; can_configure: boolean;
  steps: { id: string; label: string; done: boolean; optional?: boolean; detail?: unknown }[];
}
export interface Sources {
  connections: { name: string; engine: string; identity: string; demo: boolean }[];
  data_sources: { id: string; name: string; engine: string; connection: string; description: string; demo: boolean }[];
  catalog: string | null;
}
export interface DemoPack { id: string; title: string; industry: string; description: string; installed: boolean; }
