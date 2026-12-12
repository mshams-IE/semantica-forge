import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, CheckCheck, Eraser, History, Network, Pencil, RefreshCw, Rocket, X } from "lucide-react";
import { api, ApiError, type DiscoveryRun, type Me, type Product, type ReviewItem, type ReviewState } from "../lib/api";
import { Empty, ErrorState, Loading, PageHead, StatusBadge, timeAgo, useToast } from "../components/ui";

const SECTIONS = [["datasets", "Datasets"], ["fields", "Fields"], ["relationships", "Relationships"], ["metrics", "Metrics"], ["glossary_terms", "Glossary terms"]] as const;
const RISK_TEXT: Record<string, string> = {
  low_confidence: "Low confidence", sensitive: "Possibly sensitive data", data_only_evidence: "Data evidence only (no name match)",
  orphan_keys: "Orphan keys: some values have no match", ambiguous_target: "Other targets also fit", unknown_columns: "References unknown columns",
  business_metric: "Business metric: needs a person",
};
const DECISION_CLS: Record<string, string> = { accept: "ok", edit: "info", reject: "fail", pending: "" };

function Confidence({ value }: { value: number }) {
  return <span className="conf" title={`Confidence ${Math.round(value * 100)}%`}><span style={{ width: `${Math.round(value * 100)}%` }} /></span>;
}

function Detail({ item, state, canDecide, onDecide, onRegenerate, busy }: {
  item: ReviewItem; state: ReviewState; canDecide: boolean; busy: boolean;
  onDecide: (d: { decision: string; note?: string; overrides?: Record<string, unknown> }) => void;
  onRegenerate: (table: string, context: string) => void;
}) {
  const [note, setNote] = useState(item.note ?? "");
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [ctx, setCtx] = useState("");
  useEffect(() => { setNote(item.note ?? ""); setEdit({}); setCtx(""); }, [item.id, item.section]);
  const el = item.element as Record<string, unknown>;
  const ev = item.evidence as Record<string, unknown>;
  const current = (k: string) => String((item.overrides[k] ?? el[k] ?? "") as string);
  const alts = (ev.alternatives as { to: string; match_ratio: number | null; name_score: number | null }[] | undefined) ?? [];
  return (
    <div className="stack">
      <div>
        <div className="row wrap" style={{ gap: 8 }}>
          <span className="badge">{item.section.replace("_", " ")}</span>
          <span className={`badge ${DECISION_CLS[item.decision]}`}>{item.decision}</span>
          {item.explicit && <span className="badge warn" title="Policy: needs an explicit decision regardless of confidence">explicit approval</span>}
        </div>
        <h2 style={{ marginTop: 8, wordBreak: "break-word" }}>{item.label}</h2>
        <div className="faint mono" style={{ fontSize: 12, wordBreak: "break-all" }}>{item.id}</div>
      </div>
      <div className="row" style={{ gap: 10 }}><Confidence value={item.confidence} /><span className="mono">{Math.round(item.confidence * 100)}%</span>
        <span className="faint" style={{ fontSize: 12 }}>LLM or profiler confidence — evidence, not proof</span></div>
      {item.risks.length > 0 && <div className="stack tight">{item.risks.map((r) => <div key={r} className="notice warn" style={{ padding: "6px 10px" }}><AlertTriangle size={14} aria-hidden /> {RISK_TEXT[r] ?? r}</div>)}</div>}
      {item.rationale && <div><b>Rationale</b><p className="muted">{item.rationale}</p></div>}
      {"description" in el && <div><b>Proposed definition</b><p className="muted">{String(item.overrides.description ?? el.description ?? "") || "—"}</p></div>}
      {"expression" in el && <div><b>Expression</b><pre className="code">{current("expression")}</pre></div>}
      <div><b>Evidence</b>
        <dl className="kv">{Object.entries(ev).filter(([k, v]) => k !== "alternatives" && v != null && v !== "" && !(Array.isArray(v) && !v.length)).map(([k, v]) => (
          <div key={k} style={{ display: "contents" }}><dt>{k.replace(/_/g, " ")}</dt><dd className="mono">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>))}
        </dl></div>
      {alts.length > 0 && <div><b>Alternative mappings</b>
        <table className="data compact"><thead><tr><th>Target</th><th>Match</th><th>Name</th></tr></thead><tbody>
          <tr><td className="mono">{String(el.to)}.{String(el.to_column)} <span className="badge accent">proposed</span></td><td>{ev.match_ratio != null ? `${Math.round(Number(ev.match_ratio) * 100)}%` : "—"}</td><td>{String(ev.name_score ?? "—")}</td></tr>
          {alts.map((a) => <tr key={a.to}><td className="mono">{a.to}</td><td>{a.match_ratio != null ? `${Math.round(a.match_ratio * 100)}%` : "—"}</td><td>{a.name_score ?? "—"}</td></tr>)}
        </tbody></table></div>}
      {item.editable.length > 0 && (
        <details open={Object.keys(edit).length > 0}><summary className="btn sm ghost" style={{ display: "inline-flex" }}><Pencil size={14} /> Edit</summary>
          <div className="stack tight" style={{ marginTop: 8 }}>
            {item.editable.map((k) => (
              <div className="field" key={k}><label htmlFor={`e-${k}`}>{k}</label>
                {k === "description" || k === "definition" || k === "expression"
                  ? <textarea id={`e-${k}`} className="input" rows={k === "expression" ? 2 : 3} defaultValue={current(k)} onChange={(e) => setEdit((s) => ({ ...s, [k]: e.target.value }))} />
                  : k === "role" ? <select id={`e-${k}`} className="input" defaultValue={current(k)} onChange={(e) => setEdit((s) => ({ ...s, [k]: e.target.value }))}>{["identifier", "foreign_key", "time", "measure", "dimension", "attribute"].map((r) => <option key={r}>{r}</option>)}</select>
                  : k === "kind" ? <select id={`e-${k}`} className="input" defaultValue={current(k)} onChange={(e) => setEdit((s) => ({ ...s, [k]: e.target.value }))}>{["fact", "dimension", "bridge", "lookup", "other"].map((r) => <option key={r}>{r}</option>)}</select>
                  : <input id={`e-${k}`} className="input" defaultValue={current(k)} onChange={(e) => setEdit((s) => ({ ...s, [k]: e.target.value }))} />}
              </div>))}
            <button className="btn sm" disabled={busy || Object.keys(edit).length === 0} onClick={() => onDecide({ decision: "edit", overrides: edit, note })}><Pencil size={14} /> Save edit</button>
          </div>
        </details>)}
      <div className="field"><label htmlFor="r-note">Business context or note</label><textarea id="r-note" className="input" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why you decided this; kept with the decision" /></div>
      <div className="row wrap">
        <button className="btn primary" disabled={busy || !canDecide} onClick={() => onDecide({ decision: "accept", note })} title={canDecide ? undefined : "Needs the reviewer role"}><Check size={16} /> Accept</button>
        <button className="btn danger" disabled={busy || !canDecide} onClick={() => onDecide({ decision: "reject", note })}><X size={16} /> Reject</button>
        {item.decision !== "pending" && <button className="btn ghost" disabled={busy} onClick={() => onDecide({ decision: "clear" })}><Eraser size={16} /> Clear</button>}
      </div>
      {item.section === "datasets" && (
        <div className="card stack tight" style={{ background: "var(--surface-2)" }}>
          <b>Ask the AI to try again</b>
          <textarea className="input" rows={2} aria-label="Business context for regeneration" placeholder="e.g. EQUNR is the SAP equipment number; this table is the equipment master" value={ctx} onChange={(e) => setCtx(e.target.value)} />
          <button className="btn sm" disabled={busy} onClick={() => onRegenerate(String(el.table), ctx)}><RefreshCw size={14} /> Regenerate this dataset and its fields</button>
          <span className="faint" style={{ fontSize: 12 }}>Clears earlier decisions on this dataset and its fields.</span>
        </div>)}
      {item.history.length > 0 && <div><b><History size={14} aria-hidden /> History</b>
        <ul className="events">{item.history.map((h, i) => <li key={i}><b>{h.decision}</b> by {h.actor} · {timeAgo(h.at)}{h.note ? ` — ${h.note}` : ""}</li>)}</ul></div>}
      {state.status === "published" && <p className="faint" style={{ fontSize: 12 }}>This run was published; further decisions publish as a new revision.</p>}
    </div>
  );
}

export default function Review() {
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const run = params.get("run");
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/me") });
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api.get<DiscoveryRun[]>("/api/discovery/runs") });
  const reviewable = runs.data?.filter((r) => ["proposed", "published"].includes(r.status)) ?? [];
  useEffect(() => { if (!run && reviewable.length) setParams({ run: reviewable[0].id }, { replace: true }); }, [run, reviewable.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const state = useQuery({ queryKey: ["review", run], enabled: !!run, queryFn: () => api.get<ReviewState>(`/api/review/${run}`) });
  const [section, setSection] = useState<string>("datasets");
  const [sel, setSel] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "pending" | "explicit" | "risky">("pending");
  const [threshold, setThreshold] = useState<number | null>(null);
  const s = state.data;
  const items = useMemo(() => (s?.items ?? []).filter((i) => i.section === section).filter((i) =>
    filter === "all" ? true : filter === "pending" ? i.decision === "pending" : filter === "explicit" ? i.explicit : i.risks.length > 0), [s, section, filter]);
  const item = s?.items.find((i) => `${i.section}|${i.id}` === sel) ?? items[0];
  const roles = me.data?.roles ?? [];
  const canDecide = roles.includes("reviewer") || roles.includes("admin");
  const t = threshold ?? s?.threshold ?? 0.9;
  const eligible = s?.items.filter((i) => i.decision === "pending" && !i.explicit && i.confidence >= t).length ?? 0;
  const onResult = (data: ReviewState) => qc.setQueryData(["review", run], data);
  const onError = (e: unknown) => {
    if (e instanceof ApiError && e.status === 409) { toast("Someone else changed this review. Reloaded the latest version."); qc.invalidateQueries({ queryKey: ["review", run] }); }
    else toast((e as Error).message);
  };
  const decide = useMutation({ mutationFn: (d: { decision: string; note?: string; overrides?: Record<string, unknown> }) =>
    api.post<ReviewState>(`/api/review/${run}/decisions`, { version: s!.version, decisions: [{ section: item!.section, id: item!.id, ...d }] }), onSuccess: onResult, onError });
  const bulk = useMutation({ mutationFn: () => api.post<ReviewState>(`/api/review/${run}/bulk-accept`, { version: s!.version, threshold: t }),
    onSuccess: (d) => { onResult(d); toast("Accepted the eligible low-risk proposals."); }, onError });
  const regen = useMutation({ mutationFn: (v: { table: string; context: string }) => api.post<ReviewState>(`/api/review/${run}/regenerate`, { version: s!.version, ...v }),
    onSuccess: (d) => { onResult(d); toast("Regenerated."); }, onError });
  const publish = useMutation({ mutationFn: () => api.post<{ model_id: string; revision: string }>(`/api/review/${run}/publish`, { version: s!.version }),
    onSuccess: (r) => { toast(`Published ${r.model_id} revision ${r.revision.slice(0, 10)}`); qc.invalidateQueries(); }, onError });
  const busy = decide.isPending || bulk.isPending || regen.isPending || publish.isPending;

  return (
    <div className="page wide">
      <PageHead eyebrow="Review studio" title="Decide what becomes business knowledge"
        actions={<select className="input" aria-label="Discovery run" style={{ minWidth: 300 }} value={run ?? ""} onChange={(e) => { setParams({ run: e.target.value }); setSel(null); }}>
          <option value="" disabled>Choose a run</option>
          {reviewable.map((r) => <option key={r.id} value={r.id}>{r.model_id} · {r.id} · {r.status}</option>)}
        </select>}>
        Every proposal shows its evidence and the AI's rationale. Business metrics, ambiguous joins and possibly sensitive
        fields always need a person's explicit decision; only accepted and edited elements are published.
      </PageHead>
      {runs.isLoading ? <Loading /> : !run ? <NothingToReview /> :
        state.isLoading ? <Loading lines={6} /> : state.error ? <ErrorState error={state.error} retry={() => state.refetch()} /> : (
          <>
            <section className="card row wrap review-bar" aria-label="Review summary">
              {SECTIONS.map(([k, label]) => { const c = s!.counts[k] ?? {}; const total = Object.values(c).reduce((a, b) => a + b, 0); return (
                <div key={k} className="mini-stat"><span className="faint">{label}</span><b>{(c.accept ?? 0) + (c.edit ?? 0)}/{total}</b></div>); })}
              <div className="mini-stat"><span className="faint">Need explicit decision</span><b style={{ color: s!.pending_explicit ? "var(--warn)" : undefined }}>{s!.pending_explicit}</b></div>
              <div className="spacer" />
              <label className="row" style={{ gap: 8, fontSize: 13 }}>Bulk-accept at ≥ <input type="range" min={0.5} max={1} step={0.01} value={t} onChange={(e) => setThreshold(Number(e.target.value))} aria-label="Bulk accept threshold" /><span className="mono">{t.toFixed(2)}</span></label>
              <button className="btn" disabled={busy || !canDecide || eligible === 0} onClick={() => bulk.mutate()}><CheckCheck size={16} /> Accept {eligible} low-risk</button>
              <button className="btn primary" disabled={busy || !canDecide} onClick={() => publish.mutate()}><Rocket size={16} /> {s!.status === "published" ? "Publish new revision" : "Publish model"}</button>
              <Link className="btn ghost" to={`/explorer?run=${run}`}><Network size={16} /> Graph</Link>
            </section>
            {s!.published_revision && <div className="notice ok"><Check size={16} aria-hidden /> Published as <span className="mono">&nbsp;{s!.model_id}</span>&nbsp;revision <span className="mono">&nbsp;{s!.published_revision.slice(0, 12)}</span>.</div>}
            <div className="tabs" role="tablist">
              {SECTIONS.map(([k, label]) => <button key={k} role="tab" className="tab" aria-selected={section === k} onClick={() => { setSection(k); setSel(null); }}>{label}</button>)}
              <div className="spacer" />
              <select className="input" style={{ width: 180, minHeight: 34, alignSelf: "center" }} aria-label="Filter" value={filter} onChange={(e) => setFilter(e.target.value as typeof filter)}>
                <option value="pending">Pending</option><option value="explicit">Needs explicit decision</option><option value="risky">With risks</option><option value="all">All</option>
              </select>
            </div>
            <div className="review-grid">
              <div className="card flush review-list" role="listbox" aria-label="Proposals">
                {items.length === 0 ? <Empty title="Nothing here">Change the filter to see decided items.</Empty> : items.map((i) => (
                  <button key={i.id} role="option" aria-selected={item?.id === i.id} className={`review-row${item?.id === i.id ? " on" : ""}`} onClick={() => setSel(`${i.section}|${i.id}`)}>
                    <div className="row" style={{ gap: 8 }}>
                      <span className="spacer" style={{ fontWeight: 550, textAlign: "left", wordBreak: "break-word" }}>{i.label}</span>
                      {i.explicit && <AlertTriangle size={14} aria-label="needs explicit decision" style={{ color: "var(--warn)" }} />}
                      <span className={`badge ${DECISION_CLS[i.decision]}`}>{i.decision}</span>
                    </div>
                    <div className="row" style={{ gap: 8 }}><Confidence value={i.confidence} /><span className="faint mono" style={{ fontSize: 11, wordBreak: "break-all", textAlign: "left" }}>{i.id}</span></div>
                  </button>))}
              </div>
              <div className="card review-detail">{item ? <Detail item={item} state={s!} canDecide={canDecide} busy={busy}
                onDecide={(d) => decide.mutate(d)} onRegenerate={(table, context) => regen.mutate({ table, context })} /> : <Empty title="Select a proposal" />}</div>
            </div>
            {s!.llm && Object.keys(s!.llm).length > 0 && <p className="faint" style={{ fontSize: 12 }}>Proposed by {String(s!.llm.provider)} · {String(s!.llm.model)} in {String(s!.llm.calls)} calls. Review version {s!.version}.</p>}
            <StatusBadge status="skipped">Revision comparison arrives with the model registry (phase 3)</StatusBadge>
          </>)}
    </div>
  );
}

/** No discovery run to review: point at the work that is waiting elsewhere, and at how to create some. */
function NothingToReview() {
  const products = useQuery({ queryKey: ["products"], queryFn: () => api.get<Product[]>("/api/products") });
  const waiting = (products.data ?? []).filter((p) => p.status === "review");
  return (
    <div className="stack">
      {waiting.length > 0 && <div className="card stack tight">
        <b>{waiting.length} data product{waiting.length === 1 ? "" : "s"} waiting for approval</b>
        {waiting.map((p) => <Link key={p.id} to={`/products/${p.id}`} className="hist"><StatusBadge status="warning">review</StatusBadge><span className="spacer"><b>{p.name}</b> <span className="faint">· {p.model_id}</span></span><span className="faint" style={{ fontSize: 12 }}>by {p.created_by}</span></Link>)}
      </div>}
      <Empty title="No discovery proposals to review" action={<div className="row wrap" style={{ gap: 8, justifyContent: "center" }}>
          <Link className="btn primary" to="/discovery">Start a discovery</Link><Link className="btn" to="/sources">Connect a source</Link></div>}>
        Discovery profiles your tables, then an LLM drafts names, joins and metrics for a person to accept, edit or reject here.
      </Empty>
    </div>);
}
