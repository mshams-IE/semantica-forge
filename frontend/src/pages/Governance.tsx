import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, CheckCircle2, Download, FlaskConical, History, Play, ScanSearch, ShieldCheck, TriangleAlert, XCircle } from "lucide-react";
import { api, downloadPost, type GovCheck, type GovOverview, type Me, type ModelSummary, type Product } from "../lib/api";
import { useJob } from "./DataSources";
import { Gauge } from "../components/Gauge";
import { CodeView } from "../components/CodeView";
import { Empty, Loading, PageHead, timeAgo, useToast } from "../components/ui";

type Tab = "trust" | "evaluations" | "drift" | "quality" | "traces" | "approvals" | "operations";

const tone = (s: string) => (s === "passed" || s === "correct" || s === "in_sync" ? "ok" : s === "warning" || s === "additions" || s === "refused" || s === "not_run" || s === "skipped" ? "warn" : "fail");
const Pill = ({ s }: { s: string }) => <span className={`badge ${tone(s)}`}>{s.replace("_", " ")}</span>;

function Trust({ ov }: { ov: GovOverview }) {
  const ev = ov.latest.evaluation[0];
  const dr = ov.latest.drift[0];
  const ql = ov.latest.quality;
  const qPass = ql.length ? ql.reduce((n, c) => n + Number(c.summary.passed ?? 0), 0) / Math.max(1, ql.reduce((n, c) => n + Number(c.summary.rules ?? 0), 0)) : null;
  const cov = ov.semantic_coverage == null ? null : ov.semantic_coverage * 100;   // same definition as Overview
  const fields = ov.coverage.reduce((n, c) => n + c.fields, 0), described = ov.coverage.reduce((n, c) => n + c.described_fields, 0);
  return (
    <div className="stack">
      <div className="gauges">
        <Gauge value={ev ? Number(ev.summary.grounded_accuracy) * 100 : null} label="Grounded answers correct" sub={ev ? `${ev.summary.grounded_correct}/${ev.summary.questions} · ${ev.summary.planner === "keyword" ? "deterministic" : ev.summary.planner} planner` : "no evaluation yet"} tone={ev ? (ev.status === "failed" ? "fail" : ev.status === "warning" ? "warn" : "ok") : undefined} />
        <Gauge value={ev && ev.summary.baseline_accuracy != null ? Number(ev.summary.baseline_accuracy) * 100 : null} label="Baseline text-to-SQL correct" sub={ev ? (ev.summary.baseline_run ? `${ev.summary.baseline_correct}/${ev.summary.baseline_run}` : "needs an LLM") : ""} tone="warn" />
        <Gauge value={dr ? (Number(dr.summary.breaking) ? 0 : 100) : null} label="Schema in sync" sub={dr ? `${dr.summary.breaking} breaking · ${dr.summary.additions} additions` : "not checked"} tone={dr ? (dr.status === "failed" ? "fail" : "ok") : undefined} />
        <Gauge value={qPass == null ? null : qPass * 100} label="Quality rules passing" sub={ql.length ? `${ql.length} product run(s)` : "not checked"} tone={qPass != null && qPass < 1 ? "warn" : "ok"} />
        <Gauge value={cov} label="Semantic coverage" sub={fields ? `${described} of ${fields} fields described` : "no published model"} />
      </div>
      <div className="table-wrap"><table className="data">
        <thead><tr><th>Model</th><th className="num">Datasets</th><th className="num">Metrics</th><th>Fields described</th><th>Metrics described</th><th>Ontology mapped</th><th>Ontology</th><th className="num">Products</th></tr></thead>
        <tbody>{ov.coverage.map((c) => <tr key={c.model}><td><b>{c.name}</b></td><td className="num">{c.datasets}</td><td className="num">{c.metrics}</td>
          {[c.described_fields_pct, c.described_metrics_pct, c.ontology_mapped_pct].map((p, i) => <td key={i}><div className="bar-row"><div className="bar-track"><div className="bar-fill" style={{ width: `${p}%` }} /></div><span className="mono faint" style={{ width: 38, fontSize: 12 }}>{p}%</span></div></td>)}
          <td className="faint">{c.ontology ?? "—"}</td><td className="num">{c.published_products}/{c.products}</td></tr>)}</tbody></table></div>
      <div className="card stack tight"><b>Recent checks</b>
        {[...ov.latest.evaluation, ...ov.latest.drift, ...ov.latest.quality].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 10).map((c) =>
          <div key={c.id} className="hist" style={{ cursor: "default" }}><Pill s={c.status} /><span className="spacer">{c.kind} · <b>{c.target}</b> <span className="faint mono" style={{ fontSize: 11 }}>{c.revision?.slice(0, 10)}</span></span><span className="faint" style={{ fontSize: 11 }}>{c.created_by} · {timeAgo(c.created_at)}</span></div>)}
        {!ov.latest.evaluation.length && !ov.latest.drift.length && !ov.latest.quality.length && <span className="faint">No checks yet. Run an evaluation, a drift scan or a quality check.</span>}
      </div>
    </div>
  );
}

function CheckDetail({ id }: { id: string }) {
  const q = useQuery({ queryKey: ["gov-check", id], queryFn: () => api.get<GovCheck>(`/api/governance/checks/${id}`) });
  const [open, setOpen] = useState<string | null>(null);
  if (!q.data) return <Loading />;
  const c = q.data;
  if (c.kind === "evaluation") return (
    <div className="stack">
      <div className="eval-bars">
        {(["grounded", "baseline"] as const).map((k) => {
          const rows = c.results ?? [];
          const counts = rows.reduce<Record<string, number>>((m, r) => { const s = r[k]?.status ?? "?"; m[s] = (m[s] ?? 0) + 1; return m; }, {});
          return <div key={k} className="card stack tight"><b>{k === "grounded" ? "Grounded (approved semantics)" : "Baseline (LLM text-to-SQL on raw tables)"}</b>
            <div className="stack-bar">{Object.entries(counts).map(([s, n]) => <div key={s} className={`seg-${tone(s)}`} style={{ flex: n }} title={`${s}: ${n}`}>{n} {s.replace("_", " ")}</div>)}</div></div>;
        })}
      </div>
      <div className="table-wrap"><table className="data">
        <thead><tr><th>#</th><th>Question</th><th>Grounded</th><th>Baseline</th><th>Reference rows</th><th /></tr></thead>
        <tbody>{(c.results ?? []).map((r) => <>
          <tr key={r.id}><td className="mono">{r.id}</td><td>{r.question}</td><td><Pill s={r.grounded.status} />{r.grounded.metrics && <div className="faint mono" style={{ fontSize: 11 }}>{r.grounded.metrics.join(", ")}</div>}</td>
            <td><Pill s={r.baseline.status} /></td><td className="num">{r.reference?.rows ?? "—"}</td>
            <td><button className="btn sm ghost" onClick={() => setOpen(open === r.id ? null : r.id)}>{open === r.id ? "Hide" : "Detail"}</button></td></tr>
          {open === r.id && <tr key={r.id + "d"}><td colSpan={6}><div className="two-col">
            <div className="stack tight"><b>Grounded</b><span className="faint" style={{ fontSize: 12.5 }}>{r.grounded.how ?? ""} · {r.grounded.rows ?? 0} rows vs {r.grounded.reference_rows ?? r.reference?.rows} · overlap {r.grounded.overlap ?? 0}{r.grounded.trace ? ` · trace ${r.grounded.trace}` : ""}</span></div>
            <div className="stack tight"><b>Baseline</b><span className="faint" style={{ fontSize: 12.5 }}>{r.baseline.detail ?? r.baseline.how ?? ""}</span>{r.baseline.sql && <CodeView text={r.baseline.sql} maxHeight={200} />}</div>
          </div></td></tr>}</>)}</tbody></table></div>
    </div>);
  return (
    <div className="table-wrap"><table className="data">
      <thead><tr>{c.kind === "drift" ? <><th>Dataset</th><th>Table</th><th>Status</th><th>Missing columns</th><th>New columns</th></> : <><th>Dataset</th><th>Field</th><th>Rule</th><th>Status</th><th className="num">Measured</th><th>Detail</th></>}</tr></thead>
      <tbody>{(c.results ?? []).map((r, i) => c.kind === "drift"
        ? <tr key={i}><td className="mono">{r.dataset}</td><td className="mono faint">{r.table}</td><td><Pill s={r.status} /></td><td className="mono fail-text">{(r.missing ?? []).join(", ") || r.detail || ""}</td><td className="mono faint">{(r.new ?? []).join(", ")}</td></tr>
        : <tr key={i}><td className="mono">{r.dataset}</td><td className="mono">{r.field ?? "—"}</td><td>{r.rule}{r.value ? ` (${r.value})` : ""}</td><td><Pill s={r.status} /></td><td className="num mono">{r.measured ?? "—"}</td><td className="faint" style={{ fontSize: 12 }}>{r.detail ?? ""}</td></tr>)}</tbody></table></div>
  );
}

function CheckHistory({ kind, pick }: { kind: string; pick: (id: string) => void }) {
  const h = useQuery({ queryKey: ["gov-hist", kind], queryFn: () => api.get<GovCheck[]>(`/api/governance/checks?kind=${kind}`) });
  if (!h.data?.length) return null;
  return (
    <div className="card stack tight"><b><History size={14} /> History</b>
      <div className="spark-row" aria-label="Recent results">{h.data.slice(0, 30).reverse().map((c) => <button key={c.id} className={`spark ${tone(c.status)}`} title={`${c.target} · ${c.status} · ${timeAgo(c.created_at)}`} onClick={() => pick(c.id)} />)}</div>
      {h.data.slice(0, 8).map((c) => <button key={c.id} className="hist" onClick={() => pick(c.id)}><Pill s={c.status} /><span className="spacer" style={{ textAlign: "left" }}><b>{c.target}</b> <span className="faint mono" style={{ fontSize: 11 }}>{c.revision?.slice(0, 10)}</span></span><span className="faint" style={{ fontSize: 11 }}>{timeAgo(c.created_at)}</span></button>)}
    </div>);
}

function Evaluations({ ov }: { ov: GovOverview }) {
  const qc = useQueryClient();
  const [suite, setSuite] = useState(ov.suites[0]?.id ?? "");
  const [job, setJob] = useState<string | null>(null);
  const [sel, setSel] = useState<string | null>(ov.latest.evaluation[0]?.id ?? null);
  const j = useJob(job, (x) => { qc.invalidateQueries({ queryKey: ["gov"] }); qc.invalidateQueries({ queryKey: ["gov-hist"] }); const r = x.result as { check?: string } | undefined; if (r?.check) setSel(r.check); });
  const start = useMutation({ mutationFn: () => api.post<{ job: string }>("/api/governance/evaluations", { suite }), onSuccess: (r) => setJob(r.job) });
  const running = j && !["succeeded", "failed"].includes(j.status);
  return (
    <div className="stack">
      <div className="card row wrap" style={{ gap: 10 }}><FlaskConical size={18} style={{ color: "var(--accent-text)" }} aria-hidden />
        <span>Score answers against reference SQL: grounded on approved semantics vs. an LLM writing SQL from raw tables. Every query runs as you.</span><span className="spacer" />
        <select className="input" style={{ width: 220 }} value={suite} onChange={(e) => setSuite(e.target.value)} aria-label="Reference suite">{ov.suites.map((s) => <option key={s.id} value={s.id}>{s.id} ({s.questions})</option>)}</select>
        <button className="btn primary" disabled={!suite || !!running || start.isPending} onClick={() => start.mutate()}><Play size={15} /> {running ? `${Math.round((j?.progress ?? 0) * 100)}%` : "Run evaluation"}</button></div>
      {running && <div className="progress-line"><div style={{ width: `${(j?.progress ?? 0) * 100}%` }} /><span className="faint" style={{ fontSize: 12 }}>{j?.events?.[j.events.length - 1]?.message ?? j?.stage}</span></div>}
      {!ov.suites.length && <Empty title="No reference suites" icon={<FlaskConical size={22} />}>Reference suites ship with the demo packs, in the Demo workspace.</Empty>}
      <div className="gov-grid"><div>{sel ? <CheckDetail id={sel} /> : <Empty title="No evaluation yet" icon={<FlaskConical size={22} />}>Run one to see grounded vs. baseline accuracy.</Empty>}</div><CheckHistory kind="evaluation" pick={setSel} /></div>
    </div>);
}

function Scans({ kind }: { kind: "drift" | "quality" }) {
  const qc = useQueryClient();
  const toast = useToast();
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelSummary[]>("/api/models"), enabled: kind === "drift" });
  const products = useQuery({ queryKey: ["products", "all"], queryFn: () => api.get<Product[]>("/api/products"), enabled: kind === "quality" });
  const [sel, setSel] = useState<string | null>(null);
  const run = useMutation({ mutationFn: (t: string) => api.post<GovCheck>(`/api/governance/${kind}/${t}`),
    onSuccess: (c) => { setSel(c.id); toast(`${kind === "drift" ? "Drift scan" : "Quality check"}: ${c.status}`); qc.invalidateQueries({ queryKey: ["gov"] }); qc.invalidateQueries({ queryKey: ["gov-hist"] }); } });
  const targets = kind === "drift" ? (models.data ?? []).filter((m) => m.status === "published").map((m) => ({ id: m.id, label: m.name, sub: "" }))
    : (products.data ?? []).map((p) => ({ id: p.id, label: p.name || p.id, sub: `${(p.spec?.quality ?? []).length} rule(s) · ${p.status}` }));
  return (
    <div className="stack">
      <div className="target-grid">{targets.map((t) => <div key={t.id} className="card row" style={{ gap: 8 }}>
        {kind === "drift" ? <ScanSearch size={16} aria-hidden /> : <ShieldCheck size={16} aria-hidden />}<span className="spacer"><b>{t.label}</b><div className="faint" style={{ fontSize: 12 }}>{t.sub}</div></span>
        <button className="btn sm" disabled={run.isPending} onClick={() => run.mutate(t.id)}>{kind === "drift" ? "Scan" : "Check"}</button></div>)}
        {!targets.length && <span className="faint">{kind === "drift" ? "No published models." : "No data products. Quality rules are defined on a product's Quality tab."}</span>}</div>
      {run.error && <div className="notice fail">{(run.error as Error).message}</div>}
      <div className="gov-grid"><div>{sel ? <CheckDetail id={sel} /> : <span className="faint">{kind === "drift" ? "Compare each dataset's fields with the live table columns, read as you." : "Run the product's contract quality rules against the warehouse, as you."}</span>}</div><CheckHistory kind={kind} pick={setSel} /></div>
    </div>);
}

function Traces() {
  const [status, setStatus] = useState("");
  const t = useQuery({ queryKey: ["gov-traces", status], queryFn: () => api.get<{ traces: { id: string; actor: string; channel: string; question: string; model: string | null; status: string; planner: string; rows: number; ms: number; at: string }[]; by_status: Record<string, number>; by_channel: Record<string, number> }>(`/api/governance/traces${status ? `?status=${status}` : ""}`) });
  const [open, setOpen] = useState<string | null>(null);
  const detail = useQuery({ queryKey: ["trace", open], enabled: !!open, queryFn: () => api.get<{ sql: string[] | null; steps: { step: string; detail: string }[]; plan: unknown; answer: string | null }>(`/api/traces/${open}`) });
  if (!t.data) return <Loading />;
  const total = Object.values(t.data.by_status).reduce((a, b) => a + b, 0);
  return (
    <div className="stack">
      <div className="row wrap" style={{ gap: 6 }}>
        <button className={`chip-btn ${!status ? "on" : ""}`} onClick={() => setStatus("")}>all {total}</button>
        {Object.entries(t.data.by_status).map(([k, v]) => <button key={k} className={`chip-btn ${status === k ? "on" : ""}`} onClick={() => setStatus(k)}>{k} {v}</button>)}
        <span className="spacer" /><span className="faint" style={{ fontSize: 12 }}>{Object.entries(t.data.by_channel).map(([k, v]) => `${k} ${v}`).join(" · ")}</span></div>
      <div className="gov-grid">
        <div className="table-wrap"><table className="data compact"><thead><tr><th>When</th><th>Who</th><th>Channel</th><th>Question</th><th>Status</th><th className="num">Rows</th><th className="num">ms</th></tr></thead>
          <tbody>{t.data.traces.map((x) => <tr key={x.id} className={open === x.id ? "sel" : ""} onClick={() => setOpen(x.id)} style={{ cursor: "pointer" }}>
            <td className="faint">{timeAgo(x.at)}</td><td>{x.actor}</td><td><span className="badge">{x.channel}</span></td><td>{x.question}</td><td><Pill s={x.status === "answered" ? "passed" : x.status} /></td><td className="num">{x.rows}</td><td className="num mono">{x.ms}</td></tr>)}</tbody></table></div>
        <div className="card stack tight">{!open ? <span className="faint">Select a trace to see its plan, steps and SQL.</span> : !detail.data ? <Loading /> : <>
          <b>Trace {open}</b>{detail.data.answer && <p style={{ fontSize: 13 }}>{detail.data.answer}</p>}
          <ol className="trace-steps">{detail.data.steps?.map((s, i) => <li key={i}><b>{s.step}</b> <span className="faint">{s.detail}</span></li>)}</ol>
          {detail.data.sql?.map((s, i) => <CodeView key={i} text={s} maxHeight={220} />)}</>}</div>
      </div>
    </div>);
}

function Approvals() {
  const a = useQuery({ queryKey: ["gov-approvals"], queryFn: () => api.get<{ id: number; at: string; actor: string; action: string; target: string | null; outcome: string; details: Record<string, unknown> }[]>("/api/governance/approvals") });
  const [f, setF] = useState("");
  if (!a.data) return <Loading />;
  const cats = ["review", "registry", "product", "ontology", "token", "config", "roles", "demo"];
  const rows = a.data.filter((x) => !f || x.action.startsWith(f));
  const csv = () => {
    const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const text = ["at,actor,action,target,outcome,details", ...rows.map((r) => [r.at, r.actor, r.action, r.target, r.outcome, JSON.stringify(r.details)].map(esc).join(","))].join("\n");
    const url = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
    const el = document.createElement("a"); el.href = url; el.download = "semantic-forge-approvals.csv"; el.click(); setTimeout(() => URL.revokeObjectURL(url), 2000);
  };
  return (
    <div className="stack">
      <div className="row wrap" style={{ gap: 6 }}><button className={`chip-btn ${!f ? "on" : ""}`} onClick={() => setF("")}>everything</button>
        {cats.map((c) => <button key={c} className={`chip-btn ${f === c ? "on" : ""}`} onClick={() => setF(c)}>{c}</button>)}<span className="spacer" />
        <button className="btn sm ghost" onClick={csv}><Download size={14} /> Export CSV</button></div>
      {!rows.length ? <Empty title="Nothing recorded" icon={<History size={22} />}>Approvals, publications, activations and access changes appear here.</Empty> :
        <ol className="timeline">{rows.map((r, i) => <li key={r.id} style={{ animationDelay: `${Math.min(i, 20) * 25}ms` }} className={`tl ${r.outcome}`}>
          <span className="tl-dot" />{r.outcome === "ok" ? <CheckCircle2 size={14} className="ok-text" /> : r.outcome === "denied" ? <XCircle size={14} className="fail-text" /> : <TriangleAlert size={14} />}
          <span className="mono" style={{ fontSize: 12.5 }}>{r.action}</span> <b>{r.target}</b> <span className="faint">by {r.actor} · {new Date(r.at).toLocaleString()}</span></li>)}</ol>}
    </div>);
}

function Operations({ ov }: { ov: GovOverview }) {
  const toast = useToast();
  const qc = useQueryClient();
  const backup = useMutation({ mutationFn: () => downloadPost("/api/governance/backup"), onSuccess: (r) => toast(`Backup ${r.name} downloaded (${(r.size / 1024).toFixed(0)} KB)`) });
  const prune = useMutation({ mutationFn: () => api.post<{ audit_events: number; traces: number; checks: number; cutoff: string }>("/api/governance/retention/run"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["gov-approvals"] }) });
  return (
    <div className="two-col">
      <div className="card stack tight"><b><Archive size={15} /> Backup</b>
        <p className="muted" style={{ fontSize: 13 }}>A zip of the application database, the document index and the Helios registry and artifacts, with a SHA-256 manifest. Secrets stay encrypted. Restoring them needs the same <span className="mono">SF_SECRET_KEY</span>. With PostgreSQL, back up the application database with your database tooling.</p>
        <p className="muted" style={{ fontSize: 13 }}>Restore offline, with the application stopped: <span className="mono">semantic-forge restore &lt;zip&gt; [--force]</span>. Archives are verified before anything is touched, and existing data is moved aside.</p>
        <button className="btn primary" disabled={backup.isPending} onClick={() => backup.mutate()}><Download size={15} /> {backup.isPending ? "Creating…" : "Create and download backup"}</button>
        {backup.error && <div className="notice fail">{(backup.error as Error).message}</div>}</div>
      <div className="card stack tight"><b><History size={15} /> Retention</b>
        <p className="muted" style={{ fontSize: 13 }}>Audit events, query traces and check results older than <b>{ov.retention_days} days</b> are removed at every start. Change the period under Admin → Discovery and governance policies.</p>
        <button className="btn" disabled={prune.isPending} onClick={() => prune.mutate()}>Apply retention now</button>
        {prune.data && <div className="notice ok" style={{ fontSize: 13 }}>Removed {prune.data.audit_events} audit events, {prune.data.traces} traces and {prune.data.checks} checks older than {new Date(prune.data.cutoff).toLocaleDateString()}.</div>}
        {prune.error && <div className="notice fail">{(prune.error as Error).message}</div>}</div>
    </div>);
}

export default function Governance() {
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/me") });
  const ov = useQuery({ queryKey: ["gov", "overview"], queryFn: () => api.get<GovOverview>("/api/governance/overview") });
  const [tab, setTab] = useState<Tab>("trust");
  const roles = me.data?.roles ?? [];
  const reviewer = roles.some((r) => ["admin", "reviewer", "modeler"].includes(r));
  const tabs: [Tab, string, boolean][] = [["trust", "Trust overview", true], ["evaluations", "Evaluations", reviewer], ["drift", "Schema drift", reviewer], ["quality", "Data quality", true],
    ["traces", "Query traces", reviewer], ["approvals", "Approval trail", reviewer], ["operations", "Backup and retention", roles.includes("admin")]];
  return (
    <div className="page wide">
      <PageHead eyebrow="Governance and trust" title="Governance and trust">
        Evidence that the semantics deserve trust: answers scored against reference SQL, schema drift against the live warehouse, product
        quality rules, every query trace and every approval. Every check runs as you and is kept for its retention period.
      </PageHead>
      <div className="seg big" role="tablist" aria-label="Governance views">{tabs.filter((t) => t[2]).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}</div>
      {!ov.data ? <Loading /> : <>
        {tab === "trust" && <Trust ov={ov.data} />}
        {tab === "evaluations" && <Evaluations ov={ov.data} />}
        {tab === "drift" && <Scans kind="drift" />}
        {tab === "quality" && <Scans kind="quality" />}
        {tab === "traces" && <Traces />}
        {tab === "approvals" && <Approvals />}
        {tab === "operations" && <Operations ov={ov.data} />}
      </>}
    </div>
  );
}
