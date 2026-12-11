import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { CheckCircle2, ExternalLink, FileSearch, FileText, Lock, Search, TriangleAlert } from "lucide-react";
import { api, type DocHit, type DocSearch } from "../lib/api";
import { Empty, Loading, PageHead } from "../components/ui";

const SAMPLES = ["bearing temperature inspection", "mechanical seal replacement", "installation operation manual", "decommissioning historian", "P-999Z spare"];

function Snippet({ text }: { text: string }) {
  const parts = text.split(/(\[\[.*?\]\])/g);
  return <p className="doc-snippet">{parts.map((p, i) => p.startsWith("[[") ? <mark key={i}>{p.slice(2, -2)}</mark> : <span key={i}>{p}</span>)}</p>;
}

/** Documents on the left, the warehouse records their identifiers resolve to on the right. */
function LinkGraph({ hits, focus, onFocus }: { hits: DocHit[]; focus: string | null; onFocus: (id: string | null) => void }) {
  const assets = useMemo(() => {
    const m = new Map<string, { label: string; cls: string; docs: string[]; verified: boolean }>();
    for (const d of hits) for (const i of d.identifiers) {
      const key = i.status === "verified" ? `${i.class}:${i.text}` : `?:${i.text}`;
      const cur = m.get(key) ?? { label: i.text, cls: i.class ?? "unverified", docs: [], verified: i.status === "verified" };
      if (!cur.docs.includes(d.id)) cur.docs.push(d.id);
      m.set(key, cur);
    }
    return [...m.entries()].slice(0, 18);
  }, [hits]);
  const docs = hits.slice(0, 12);
  const H = Math.max(docs.length, assets.length) * 30 + 30, W = 440;
  const dy = (i: number) => 24 + i * ((H - 40) / Math.max(1, docs.length - 1 || 1));
  const ay = (i: number) => 24 + i * ((H - 40) / Math.max(1, assets.length - 1 || 1));
  if (!assets.length) return null;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="link-graph" role="img" aria-label="Documents linked to warehouse records by verified identifiers">
      {assets.map(([k, a], ai) => a.docs.map((did) => {
        const di = docs.findIndex((d) => d.id === did);
        if (di < 0) return null;
        const on = !focus || focus === did || focus === k;
        return <path key={k + did} d={`M172,${dy(di)} C 220,${dy(di)} 220,${ay(ai)} 268,${ay(ai)}`} className={`lg-link ${a.verified ? "ok" : "bad"}`} style={{ opacity: on ? 0.9 : 0.08 }} />;
      }))}
      {docs.map((d, i) => (
        <g key={d.id} transform={`translate(0,${dy(i)})`} className="lg-node" onMouseEnter={() => onFocus(d.id)} onMouseLeave={() => onFocus(null)}>
          <rect x={2} y={-11} width={170} height={22} rx={6} className={`lg-doc ${focus === d.id ? "on" : ""}`} />
          <text x={10} y={4} className="lg-txt"><title>{d.title}</title>{d.id} · {d.doc_type.length > 16 ? d.doc_type.slice(0, 15) + "…" : d.doc_type}</text>
        </g>))}
      {assets.map(([k, a], i) => (
        <g key={k} transform={`translate(0,${ay(i)})`} className="lg-node" onMouseEnter={() => onFocus(k)} onMouseLeave={() => onFocus(null)}>
          <circle cx={274} cy={0} r={5} className={a.verified ? "lg-dot ok" : "lg-dot bad"} />
          <text x={284} y={4} className="lg-txt mono">{a.label.length > 24 ? a.label.slice(0, 23) + "…" : a.label}</text>
        </g>))}
    </svg>
  );
}

function Hit({ d }: { d: DocHit }) {
  const ver = d.identifiers.filter((i) => i.status === "verified");
  const bad = d.identifiers.filter((i) => i.status !== "verified");
  return (
    <div className="card doc-hit">
      <div className="row wrap" style={{ gap: 8 }}><FileText size={16} aria-hidden style={{ color: "var(--accent-text)" }} /><b>{d.title}</b>
        <span className="badge">{d.doc_type}</span>{d.restricted && <span className="badge warn"><Lock size={11} /> restricted</span>}
        <span className="spacer" /><span className="faint mono" style={{ fontSize: 11 }}>{d.id}{d.updated ? ` · ${d.updated}` : ""}</span>
        {d.url && <a className="btn sm ghost" href={d.url} target="_blank" rel="noopener noreferrer"><ExternalLink size={13} /> Open</a>}</div>
      <Snippet text={d.snippet} />
      {(ver.length > 0 || bad.length > 0) && <div className="row wrap" style={{ gap: 6 }}>
        {ver.map((i) => <span key={i.text} className="id-chip ok" title={`${i.dataset}.${i.column} = ${i.text}`}><CheckCircle2 size={12} /> {i.text} <span className="faint">→ {i.class}{i.key && i.key !== i.text ? ` · ${i.key}` : ""}</span></span>)}
        {bad.map((i) => <span key={i.text} className="id-chip bad" title={i.note}><TriangleAlert size={12} /> {i.text} <span className="faint">not in your warehouse data</span></span>)}
      </div>}
      <div className="faint" style={{ fontSize: 11.5 }}>{d.source}</div>
    </div>
  );
}

export default function Documents() {
  const status = useQuery({ queryKey: ["doc-status"], queryFn: () => api.get<{ adapter: string; enabled: boolean; documents?: number; endpoint?: string; verification: boolean }>("/api/documents/status") });
  const [q, setQ] = useState("");
  const [focus, setFocus] = useState<string | null>(null);
  const search = useMutation({ mutationFn: (text: string) => api.get<DocSearch>(`/api/documents/search?q=${encodeURIComponent(text)}&limit=12`) });
  const go = (text: string) => { if (text.trim().length >= 2) { setQ(text); search.mutate(text); } };
  // ?q=… runs a question on arrival (used by the guided demo and shareable links); the parameter is then cleared
  const [params, setParams] = useSearchParams();
  useEffect(() => {
    const preset = params.get("q");
    if (preset) { go(preset); setParams({}, { replace: true }); }
  }, [params]); // eslint-disable-line react-hooks/exhaustive-deps
  const r = search.data;
  const verified = r ? r.results.reduce((n, d) => n + d.identifiers.filter((i) => i.status === "verified").length, 0) : 0;
  return (
    <div className="page wide">
      <PageHead eyebrow="Document intelligence" title="Documents, linked to the data">
        Search manuals, inspection reports and notes. You only see documents your role may read. Equipment numbers, tags and model numbers in
        the text are checked against the warehouse as you, through the ontology's identifier mapping. Only exact matches count.
      </PageHead>
      {status.isLoading ? <Loading /> : !status.data?.enabled ? (
        <Empty title="Document search is off" icon={<FileSearch size={22} />}>An admin can turn it on under Admin → Document intelligence: use the built-in index (installed with the Refinery demo pack) or connect your enterprise search endpoint.</Empty>) : <>
        <form className="card ask-box" onSubmit={(e) => { e.preventDefault(); go(q); }}>
          <Search size={20} aria-hidden style={{ color: "var(--accent-text)" }} />
          <input className="ask-input" aria-label="Search documents" placeholder="e.g. bearing temperature on pumps" value={q} onChange={(e) => setQ(e.target.value)} />
          <span className="badge">{status.data.adapter === "builtin" ? `built-in index · ${status.data.documents} docs` : "enterprise search"}</span>
          <button className="btn primary" disabled={search.isPending || q.trim().length < 2}>{search.isPending ? "Searching…" : "Search"}</button>
        </form>
        <div className="row wrap" style={{ gap: 6 }}>{SAMPLES.map((s) => <button key={s} className="chip-btn" onClick={() => go(s)}>{s}</button>)}</div>
        {search.error && <div className="notice fail">{(search.error as Error).message}</div>}
        {r && (r.results.length === 0 ? <Empty title="No documents you can read match" icon={<FileSearch size={22} />}>Try other words. Restricted documents are left out of results entirely.</Empty> : (
          <div className="docs-grid">
            <div className="stack">{r.results.map((d) => <Hit key={d.id} d={d} />)}</div>
            <aside className="stack">
              <div className="card stack tight"><b>Linked records</b>
                <span className="faint" style={{ fontSize: 12 }}>{verified} verified identifier(s) in {r.results.length} document(s) · {r.ms} ms</span>
                <LinkGraph hits={r.results} focus={focus} onFocus={setFocus} /></div>
              <div className="card stack tight"><b>Verified against</b>
                {r.verified_against.length ? r.verified_against.map((s) => <div key={s.class + s.dataset} className="row" style={{ gap: 6, fontSize: 12.5 }}>
                  <span className={`dot ${s.status === "ok" ? "answered" : "denied"}`} /> <b>{s.class}</b> <span className="mono faint">{s.dataset}</span><span className="spacer" />
                  <span className="faint">{s.status === "ok" ? `${s.values} values` : s.reason}</span></div>) : <span className="faint" style={{ fontSize: 12.5 }}>No published ontology mapping, so identifiers were not checked.</span>}
              </div>
            </aside>
          </div>))}
      </>}
    </div>
  );
}
