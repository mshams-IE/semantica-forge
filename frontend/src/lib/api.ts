// A small typed client for the Semantic Forge API. Errors carry the HTTP status so pages
// can show the right state (403 = permission denied, 401 = signed out, 5xx = service error).

export class ApiError extends Error {
  constructor(public status: number, message: string, public requestId?: string) {
    super(message);
  }
}

/** The workspace this page is showing. Every response names the workspace that answered; if another tab
 *  switched (the choice is a cookie), this page refreshes everything instead of mixing Live and Demo. */
let shownWorkspace: string | null = null;
export const setShownWorkspace = (w: string) => { shownWorkspace = w; };
export const WORKSPACE_EVENT = "sf-workspace-changed";

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    credentials: "same-origin",
  });
  const answered = res.headers.get("X-SF-Workspace");
  if (answered && shownWorkspace && answered !== shownWorkspace) {
    shownWorkspace = answered;
    window.dispatchEvent(new CustomEvent(WORKSPACE_EVENT, { detail: answered }));
  }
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
export interface Me { username: string; roles: string[]; role_labels: Record<string, string>; auth_method: string; mode: "demo" | "enterprise"; first_admin?: boolean; workspace?: "live" | "demo"; }

export interface WorkspaceInfo {
  current: "live" | "demo"; default: "live" | "demo"; policy: "presenters" | "everyone" | "off"; available: ("live" | "demo")[];
  demo: { packs: string[]; models: number }; live: { models: number };
}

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
  products: { total: number; published: number; active: number; in_review: number };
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

// ---------------------------------------------------------------- phase 2
export interface DiscoveryRun {
  id: string; model_id: string; data_source_id: string; objective: string; domain: string; databases: string[]; tables: string[];
  status: string; job_id: string | null; review_version: number; published_revision: string | null; created_by: string; created_at: string; updated_at: string | null;
  summary: {
    harvest?: { tables: number; columns: number; rows: number; glossary_terms: number; queries: number };
    profile?: { relationships: number; suggested: number; rejected: number; keys: number; scout?: { relationships_added: number; primary_keys_added: string[]; pairs_checked: number } };
    propose?: Record<string, Record<string, number>>;
    held?: { reason: string; tables: string[]; limit: number };
    awaiting?: string; published?: { revision: string; by: string; at: string };
  };
  job?: JobSummary;
}
export interface GraphNode { id: string; label: string; table: string; database: string; kind: string; rows: number | null; columns: { name: string; type: string; key: boolean; label?: string }[]; description: string; confidence: number | null; decision: string | null; layer: string; metrics?: string[]; }
export interface GraphEdge { id: string; source: string; target: string; label: string; status: string; confidence: number | null; match_ratio: number | null; distinct_values?: number; unmatched?: number; origin: string; decision: string | null; cardinality: string; kind: string; }
export interface Graph { source: { kind: string; id: string }; nodes: GraphNode[]; edges: GraphEdge[]; }
export interface ReviewItem {
  section: string; id: string; label: string; confidence: number; rationale: string | null; decision: string; note: string | null;
  overrides: Record<string, unknown>; element: Record<string, unknown>; evidence: Record<string, unknown>; risks: string[];
  explicit: boolean; bulk_eligible: boolean; editable: string[]; history: { decision: string; actor: string; at: string; note: string | null }[];
}
export interface ReviewState { run_id: string; model_id: string; version: number; status: string; published_revision: string | null; threshold: number; llm: Record<string, unknown>; counts: Record<string, Record<string, number>>; items: ReviewItem[]; pending_explicit: number; editors: string[]; }

// ---------------------------------------------------------------- phase 3
export interface RegistryModel extends ModelSummary { products: { id: string; name: string; status: string }[]; }
export interface Revision { id: string; published_at: string; published_by: string | null; ossie_version: string | null; size_bytes: number; discovery_run_id: string | null; source: string; counts: Record<string, number>; active: boolean; }
export interface RegistryDetail {
  model: { id: string; name: string; description: string; status: string; data_sources: string[] };
  active: string | null; active_sequence: number | null; revisions: Revision[];
  activations: { revision_id: string; sequence: number; at: string; by: string | null; previous: string | null }[];
}
export interface ModelDiff { [section: string]: { added: string[]; removed: string[]; changed: { name: string; changes: Record<string, [unknown, unknown]> }[] } | Record<string, Record<string, number>>; }
export interface ProductSpec {
  purpose?: string; usage?: string; limitations?: string; datasets: string[]; metrics: string[]; business_rules: string[];
  quality: { dataset: string; field: string; rule: string; value?: string; description?: string }[];
  freshness: { value: number | null; unit: string }; retention_days?: number | null; access: { role: string; access: string; description: string }[];
  consumers: string[]; tags: string[]; materialization: { mode: string; name?: string | null; dimensions?: string[] }; pinned_revision?: string;
}
export interface Product {
  id: string; name: string; domain: string; owner: string; steward: string; status: string; model_id: string; version: number; spec: ProductSpec;
  created_by: string; created_at: string; updated_at: string | null; row_version: number; description: string;
  versions?: { version: number; status: string; model_revision: string | null; note: string | null; created_by: string; created_at: string }[];
  events?: { from: string; to: string; actor: string; note: string | null; at: string }[];
  contract?: { yaml: string; errors: string[]; valid: boolean };
  checks?: { id: string; label: string; ok: boolean }[]; next?: string[];
}
export interface CatalogEntry { id: string; name: string; domain: string; owner: string; steward: string; status: string; version: number; model_id: string; model_revision: string | null; purpose: string; metrics: string[]; datasets: string[]; consumers: string[]; tags: string[]; freshness: { value: number | null; unit: string } | null; }

// ---------------------------------------------------------------- phase 4
export interface AskStep { step: string; detail: string; status: string; ms: number; [k: string]: unknown; }
export interface AskResult {
  question: string; status: "answered" | "refused" | "denied" | "error"; message?: string; suggestions?: string[];
  model?: string; planner?: string; plan?: { metrics: string[]; dimensions?: string[]; filters?: { column: string; op: string; value: unknown }[]; assumptions?: string[] };
  product?: { id: string; name: string; version: number }; answer?: string; columns?: string[]; rows?: Record<string, unknown>[]; combined?: boolean; sql?: string[];
  chart?: { type: "bar" | "line"; x: string; series: string[]; stack_by: string | null } | null;
  evidence?: { definitions: { name: string; description: string; expression: string; dataset: string }[]; tables: string[]; join_path: string[][]; facts: string[];
    model: string; revision: string | null; pinned: boolean; identity: { user: string; mode: string; note: string }; assumptions: string[];
    documents?: { id: string; title: string; doc_type: string | null; url: string | null; mentions: string[] }[] };
  steps: AskStep[]; duration_ms: number; trace_id: string;
  labels?: Record<string, string>; interpretation?: string; partial?: boolean; not_applied?: string[];
}
export interface TraceSummary { id: string; actor: string; channel: string; question: string; model: string | null; status: string; planner: string; rows: number; ms: number; at: string; }

// ---------------------------------------------------------------- phase 5
export interface AgentToken { id: string; name: string; owner: string; hint: string; tools: string[] | null; models: string[] | null;
  created_at: string; expires_at: string; state: "active" | "expired" | "revoked"; last_used_at: string | null; use_count: number; token?: string; }
export interface AgentTool { name: string; description: string; input_schema: { properties?: Record<string, { type?: string; description?: string }>; required?: string[] };
  effect: "read" | "query"; source: "helios" | "semantic-forge"; enabled: boolean; }
export interface AuditItem { id: number; at: string; actor: string; action: string; target: string | null; outcome: string; details: Record<string, unknown>; }

// ---------------------------------------------------------------- phase 6
export interface OntoClass { name: string; layer: string; kind: string; abstract?: boolean; description?: string; parent: string | null;
  attributes: { name: string; range: string; identifier: boolean; multivalued: boolean }[]; mapped_to: string | null; }
export interface OntoMapping { class: string; dataset: string; table: string | null; primary: string[]; display: string[]; aliases: string[];
  alias_templates: string[]; attributes: { attribute: string; columns: string[] }[]; }
export interface OntoView { classes: OntoClass[]; links: { from: string; to: string; via: string }[]; enums: { name: string; values: string[] }[];
  mappings: OntoMapping[]; relationships: { relationship: string; edge: string }[]; concepts: { term: string; class: string; element: string }[];
  stats: { classes: number; attributes: number; enums: number; mapped: number; kinds: Record<string, number>; nodes: number; edges: number }; }
export interface OntoVersion { id: string; ontology: string; version: string; model_id: string | null; status: "draft" | "published" | "retired";
  source: string; notes: string; sha256: string; created_by: string; created_at: string; published_by: string | null; published_at: string | null;
  schema_yaml?: string; mapping_yaml?: string | null; problems?: string[]; content_hash?: string; view?: OntoView; }
export interface OntoProposal { id: string; class: string; parent: string; kind: string; dataset?: string; relationship?: string; description?: string;
  primary?: string[]; display?: string[]; rationale: string; confidence: number; source: string; }
export interface DocIdentifier { text: string; status: "verified" | "not_found"; class?: string; dataset?: string; column?: string; key?: string; note?: string; }
export interface DocHit { id: string; title: string; doc_type: string; source: string; acl: string[] | null; updated: string; snippet: string;
  score: number | null; url: string | null; identifiers: DocIdentifier[]; restricted: boolean; }
export interface DocSearch { query: string; adapter: string; results: DocHit[]; verified_against: { class: string; dataset: string; status: string; values?: number; reason?: string }[]; ms: number; }

// ---------------------------------------------------------------- phase 7
export interface GovCheck { id: string; kind: "evaluation" | "drift" | "quality"; target: string; revision: string | null;
  status: "passed" | "warning" | "failed" | "error"; summary: Record<string, number | string | null>; created_by: string; created_at: string;
  results?: Record<string, any>[]; } // eslint-disable-line @typescript-eslint/no-explicit-any
export interface Coverage { model: string; name: string; datasets: number; metrics: number; fields: number; described_fields: number; described_fields_pct: number; described_metrics_pct: number;
  ontology_mapped_pct: number; products: number; published_products: number; ontology: string | null; }
export interface GovOverview { latest: Record<"evaluation" | "drift" | "quality", GovCheck[]>; coverage: Coverage[]; semantic_coverage: number | null;
  suites: { id: string; model_id: string; description: string; questions: number }[]; retention_days: number; }

export async function downloadPost(path: string): Promise<{ name: string; size: number }> {
  const res = await fetch(path, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: "{}" });
  if (!res.ok) throw new ApiError(res.status, (await res.json().catch(() => ({ detail: res.statusText }))).detail);
  const blob = await res.blob();
  const name = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "backup.zip";
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
  return { name, size: blob.size };
}
