import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Ban, BookOpen, ChevronDown, ChevronRight, Database, FileText, Fingerprint, GitBranch, Lock, MessagesSquare, Package, Send, ShieldAlert, Sparkles, TriangleAlert } from "lucide-react";
import { api, type AskResult, type CatalogEntry, type ModelSummary, type TraceSummary } from "../lib/api";
import { CodeView } from "../components/CodeView";
import { ResultChart } from "../components/Chart";
import { Empty, Loading, PageHead, timeAgo } from "../components/ui";

const STEP_LABEL: Record<string, string> = { scope: "Scope", search: "Search semantics", resolve: "Resolve", plan: "Multi-query plan", compile: "Helios compile",
  authorize: "Authorize", execute: "Execute as you", explain: "Explain", interpret: "Check coverage", error: "Error" };

/** Numbers for people: thousands separators, at most two decimals. */
export function fmt(v: unknown): string {
  if (typeof v !== "number") return v == null ? "—" : String(v);
  return Number.isInteger(v) ? v.toLocaleString() : Math.abs(v) >= 1 ? v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : v.toPrecision(3);
}

function Pipeline({ steps }: { steps: AskResult["steps"] }) {
  return (
    <ol className="pipeline" aria-label="How this answer was produced">
      {steps.map((s, i) => (
        <li key={i} className={`pl-step ${s.status}`} style={{ animationDelay: `${i * 90}ms` }}>
          <span className="pl-dot" aria-hidden />
          <div><b>{STEP_LABEL[s.step] ?? s.step}</b><span className="faint mono" style={{ fontSize: 11 }}> {s.ms} ms</span>
            <div className="muted" style={{ fontSize: 12.5 }}>{s.detail}</div></div>
        </li>))}
    </ol>
  );
}

function Answer({ r, onRephrase }: { r: AskResult; onRephrase: (q: string) => void }) {
  const [sqlOpen, setSqlOpen] = useState(false);
  const [why, setWhy] = useState(false);
  const nav = useNavigate();
  const pack = useMutation({ mutationFn: () => api.post<{ id: string }>("/api/products/from-answer", { trace_id: r.trace_id }),
    onSuccess: (p) => nav(`/products/${p.id}`) });
  const label = (c: string) => r.labels?.[c] ?? c;
  if (r.status === "refused") return (
    <div className="card answer refused">
      <div className="row"><Ban size={20} aria-hidden style={{ color: "var(--warn)" }} /><h3>Not answerable from approved semantics</h3></div>
      <p>{r.message}</p>
      {r.suggestions && r.suggestions.length > 0 && <p className="muted" style={{ fontSize: 13 }}>Closest approved metrics: {r.suggestions.map((s) => <span key={s} className="badge mono" style={{ marginRight: 4 }}>{s}</span>)}</p>}
      <p className="faint" style={{ fontSize: 12 }}>Semantic Forge refuses instead of guessing SQL. A modeler can add the missing definition through discovery and review.</p>
      <Pipeline steps={r.steps} />
    </div>);
  if (r.status === "denied" || r.status === "error") return (
    <div className={`card answer ${r.status}`}>
      <div className="row">{r.status === "denied" ? <Lock size={20} aria-hidden style={{ color: "var(--fail)" }} /> : <ShieldAlert size={20} aria-hidden style={{ color: "var(--fail)" }} />}
        <h3>{r.status === "denied" ? "The warehouse denied this query for you" : "The question could not be completed"}</h3></div>
      <p>{r.message}</p><Pipeline steps={r.steps} />
    </div>);
  const ev = r.evidence!;
  return (
    <div className="card answer">
      <div className="row wrap" style={{ gap: 8 }}>
        <Sparkles size={18} aria-hidden style={{ color: "var(--accent-text)" }} />
        {r.partial ? <span className="badge warn">Partly answered</span> : <span className="badge ok">Answered</span>}
        <span className="badge accent">{r.product ? `${r.product.name} v${r.product.version}` : r.model}</span>
        {r.combined && <span className="badge info">combined from {r.sql?.length} governed queries</span>}
        <span className="badge">{r.planner === "llm" ? "LLM planner" : "deterministic planner"}</span>
        <span className="faint" style={{ fontSize: 12 }}>{r.duration_ms} ms · trace {r.trace_id}</span>
      </div>
      {r.partial && (
        <div className="partial-banner" role="status">
          <TriangleAlert size={18} aria-hidden />
          <div className="stack tight" style={{ flex: 1 }}>
            <b>Part of your question was not applied</b>
            <div style={{ fontSize: 13 }}>Answered: <b>{r.interpretation}</b></div>
            <div className="row wrap" style={{ gap: 4, fontSize: 12.5 }}>Not applied: {r.not_applied?.map((x) => <span key={x} className="badge warn">{x}</span>)}</div>
            <div className="faint" style={{ fontSize: 12 }}>The approved model has no field or value for these words. Rephrase with a field or value it knows, or ask a modeler to add it.</div>
          </div>
          <button className="btn sm" onClick={() => onRephrase(r.question)}>Rephrase</button>
        </div>)}
      {!r.partial && r.interpretation && <div className="interp">Answered: {r.interpretation}</div>}
      <p className="answer-text">{r.answer}</p>
      {r.chart && r.rows && r.rows.length > 1 && <ResultChart type={r.chart.type} x={r.chart.x} series={r.chart.series} rows={r.rows} labels={r.labels} />}
      {r.rows && r.rows.length > 0 && (
        <div className="table-wrap" style={{ maxHeight: 320, overflowY: "auto" }}><table className="data compact">
          <thead><tr>{r.columns!.map((c) => <th key={c} title={c} className={typeof r.rows![0][c] === "number" ? "num" : ""}>{label(c)}</th>)}</tr></thead>
          <tbody>{r.rows.slice(0, 200).map((row, i) => <tr key={i}>{r.columns!.map((c) => <td key={c} className={typeof row[c] === "number" ? "num mono" : ""}>{fmt(row[c])}</td>)}</tr>)}</tbody>
        </table></div>)}
      <button className="why-strip" onClick={() => setWhy((w) => !w)} aria-expanded={why}>
        {why ? <ChevronDown size={15} /> : <ChevronRight size={15} />}<b>Why trust this</b>
        <span><BookOpen size={13} /> {ev.definitions.length} approved definition{ev.definitions.length === 1 ? "" : "s"}</span>
        <span><Database size={13} /> {ev.tables.length} table{ev.tables.length === 1 ? "" : "s"}</span>
        <span><GitBranch size={13} /> {ev.join_path.flat().length} verified join{ev.join_path.flat().length === 1 ? "" : "s"}</span>
        <span><Fingerprint size={13} /> ran as {ev.identity.user}</span>
        <span className="mono">rev {ev.revision?.slice(0, 8)}</span>
      </button>
      {why && <div className="evidence">
        <div><h4><BookOpen size={14} aria-hidden /> Definitions used</h4>{ev.definitions.map((d) => <div key={d.name} className="def"><b className="mono">{d.name}</b> — {d.description}<div className="faint mono" style={{ fontSize: 11.5 }}>{d.expression}</div></div>)}</div>
        <div><h4><Database size={14} aria-hidden /> Physical sources</h4><div className="row wrap" style={{ gap: 4 }}>{ev.tables.map((t) => <span key={t} className="badge mono">{t}</span>)}</div>
          <h4 style={{ marginTop: 10 }}><GitBranch size={14} aria-hidden /> Join path</h4>{ev.facts.map((f, i) => <div key={i} className="mono" style={{ fontSize: 12 }}>{f}{ev.join_path[i]?.length ? ` → ${ev.join_path[i].join(" → ")}` : ""}</div>)}</div>
        <div><h4><Fingerprint size={14} aria-hidden /> Identity and revision</h4>
          <div style={{ fontSize: 13 }}>Ran as <b>{ev.identity.user}</b> ({ev.identity.mode})</div><div className="faint" style={{ fontSize: 12 }}>{ev.identity.note}</div>
          <div style={{ fontSize: 13, marginTop: 6 }}>Model <b>{ev.model}</b> @ <span className="mono">{ev.revision?.slice(0, 12)}</span>{ev.pinned ? " (pinned by the product)" : " (active)"}</div>
          {ev.assumptions.length > 0 && <div className="faint" style={{ fontSize: 12, marginTop: 6 }}>How the question was read: {ev.assumptions.join(" · ")}</div>}</div>
        {ev.documents && ev.documents.length > 0 && <div><h4><FileText size={14} aria-hidden /> Related documents</h4>
          {ev.documents.map((d) => <div key={d.id} style={{ fontSize: 13, marginBottom: 4 }}><b>{d.title}</b> <span className="faint">mentions {d.mentions.join(", ")}</span></div>)}</div>}
      </div>}
      <Pipeline steps={r.steps} />
      <div className="row wrap" style={{ gap: 8 }}>
        <button className="btn sm" onClick={() => pack.mutate()} disabled={pack.isPending} title="Create a draft data product prefilled from this answer">
          <Package size={14} /> {pack.isPending ? "Creating…" : "Package as data product"}</button>
        <button className="btn sm ghost" onClick={() => setSqlOpen((o) => !o)} aria-expanded={sqlOpen}>{sqlOpen ? "Hide" : "Show"} the SQL Helios compiled</button>
        {pack.error && <span className="fail-text" style={{ fontSize: 12.5 }}>{(pack.error as Error).message}</span>}
      </div>
      {sqlOpen && r.sql?.map((s, i) => <CodeView key={i} text={s} maxHeight={320} />)}
    </div>
  );
}

export default function Ask() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [scope, setScope] = useState("");
  const [results, setResults] = useState<AskResult[]>([]);
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelSummary[]>("/api/models") });
  const catalog = useQuery({ queryKey: ["catalog", ""], queryFn: () => api.get<CatalogEntry[]>("/api/catalog") });
  const sugg = useQuery({ queryKey: ["ask-sugg"], queryFn: () => api.get<{ model: string; question: string }[]>("/api/ask/suggestions") });
  const history = useQuery({ queryKey: ["traces", "mine"], queryFn: () => api.get<TraceSummary[]>("/api/traces?mine=true&limit=15") });
  const ask = useMutation({
    mutationFn: (question: string) => {
      const [kind, id] = scope.split(":");
      return api.post<AskResult>("/api/ask", { question, model: kind === "model" ? id : null, product: kind === "product" ? id : null });
    },
    onSuccess: (r) => { setResults((x) => [r, ...x].slice(0, 6)); qc.invalidateQueries({ queryKey: ["traces"] }); },
  });
  const submit = (text: string) => { if (text.trim().length >= 3) { setQ(text); ask.mutate(text); } };
  // ?q=… runs a question on arrival (used by the guided demo and shareable links); the parameter is then cleared
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    const preset = params.get("q");
    if (preset) { submit(preset); setParams({}, { replace: true }); }
  }, [params]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="page wide">
      <PageHead eyebrow="Ask enterprise data" title="Ask in business terms">
        Answers come only from approved metrics and joins: Helios compiles the SQL, the warehouse runs it as you, and every
        answer shows its definitions, sources and trace. If the approved semantics can't answer, you get a refusal, not a guess.
      </PageHead>
      <div className="ask-grid">
        <div className="stack">
          <form className="card ask-box" onSubmit={(e) => { e.preventDefault(); submit(q); }}>
            <MessagesSquare size={20} aria-hidden style={{ color: "var(--accent-text)" }} />
            <input className="ask-input" aria-label="Your question" placeholder="e.g. Which production units have the most overdue work orders?" value={q} onChange={(e) => setQ(e.target.value)} />
            <select className="input" style={{ width: 220 }} aria-label="Scope" value={scope} onChange={(e) => setScope(e.target.value)}>
              <option value="">All published models</option>
              <optgroup label="Data products">{catalog.data?.map((c) => <option key={c.id} value={`product:${c.id}`}>{c.name}</option>)}</optgroup>
              <optgroup label="Models">{models.data?.filter((m) => m.status === "published").map((m) => <option key={m.id} value={`model:${m.id}`}>{m.name}</option>)}</optgroup>
            </select>
            <button className="btn primary" disabled={ask.isPending || q.trim().length < 3}><Send size={16} /> {ask.isPending ? "Thinking…" : "Ask"}</button>
          </form>
          {sugg.data && sugg.data.length > 0 && <div className="row wrap" style={{ gap: 6 }}>{sugg.data.slice(0, 10).map((s) => <button key={s.question} className="chip-btn" onClick={() => submit(s.question)}>{s.question}</button>)}</div>}
          {ask.isPending && <div className="card"><Loading lines={4} label="Resolving against approved semantics" /></div>}
          {ask.error && <div className="notice fail">{(ask.error as Error).message}</div>}
          {results.length === 0 && !ask.isPending ? <Empty title="Ask a question" icon={<MessagesSquare size={22} />}>Try a reference question above, or name a metric and a dimension: “cell availability by region”.</Empty>
            : results.map((r) => <div key={r.trace_id} className="stack tight"><div className="q-echo">“{r.question}”</div><Answer r={r} onRephrase={(text) => { setQ(text); setTimeout(() => document.querySelector<HTMLInputElement>(".ask-input")?.focus(), 0); }} /></div>)}
        </div>
        <aside className="card stack tight ask-history" aria-label="Your recent questions">
          <b>Your recent questions</b>
          {history.data?.length ? history.data.filter((t, i, all) => all.findIndex((x) => x.question.trim().toLowerCase() === t.question.trim().toLowerCase()) === i).map((t) => (
            <button key={t.id} className="hist" onClick={() => submit(t.question)}>
              <span className={`dot ${t.status}`} aria-label={t.status} /><span className="spacer" style={{ textAlign: "left" }}>{t.question}</span><span className="faint" style={{ fontSize: 11 }}>{timeAgo(t.at)}</span>
            </button>)) : <span className="faint" style={{ fontSize: 13 }}>None yet.</span>}
        </aside>
      </div>
    </div>
  );
}
