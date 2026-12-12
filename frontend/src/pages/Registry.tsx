import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Download, GitCompare, History, Network, RotateCcw, Upload } from "lucide-react";
import { api, ApiError, type Me, type ModelDiff, type RegistryDetail, type RegistryModel, type Sources } from "../lib/api";
import { CodeView } from "../components/CodeView";
import { Empty, ErrorState, Loading, PageHead, StatusBadge, timeAgo, useToast } from "../components/ui";

function DiffView({ d }: { d: ModelDiff }) {
  const sections = ["datasets", "fields", "relationships", "metrics"] as const;
  const empty = sections.every((s) => { const x = d[s] as { added: string[]; removed: string[]; changed: unknown[] }; return !x.added.length && !x.removed.length && !x.changed.length; });
  if (empty) return <Empty title="No semantic differences" />;
  return (
    <div className="diff">
      {sections.map((s) => {
        const x = d[s] as { added: string[]; removed: string[]; changed: { name: string; changes: Record<string, [unknown, unknown]> }[] };
        if (!x.added.length && !x.removed.length && !x.changed.length) return null;
        return (
          <div key={s} className="diff-sec">
            <h4>{s}</h4>
            {x.added.map((n) => <div key={`a${n}`} className="diff-row add"><b>+</b> <span className="mono">{n}</span></div>)}
            {x.removed.map((n) => <div key={`r${n}`} className="diff-row del"><b>−</b> <span className="mono">{n}</span></div>)}
            {x.changed.map((c) => (
              <div key={`c${c.name}`} className="diff-row chg"><b>~</b> <span className="mono">{c.name}</span>
                {Object.entries(c.changes).map(([k, [a, b]]) => (
                  <div key={k} className="diff-change"><span className="faint">{k}</span>
                    <div className="mono del-t">{String(a ?? "∅")}</div><div className="mono add-t">{String(b ?? "∅")}</div></div>))}
              </div>))}
          </div>
        );
      })}
    </div>
  );
}

function ImportDialog({ onDone }: { onDone: () => void }) {
  const toast = useToast();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api.get<Sources>("/api/sources") });
  const [text, setText] = useState("");
  const [modelId, setModelId] = useState("");
  const [name, setName] = useState("");
  const [src, setSrc] = useState("");
  const imp = useMutation({
    mutationFn: () => api.post<{ revision: string; warnings: string[] }>("/api/registry/import", { text, model_id: modelId, name, data_source_id: src }),
    onSuccess: (r) => { toast(`Imported as revision ${r.revision.slice(0, 10)}${r.warnings.length ? ` (${r.warnings.length} warnings)` : ""}`); onDone(); },
  });
  return (
    <div className="card stack">
      <h3>Import an Ossie model</h3>
      <div className="form-grid">
        <div className="field"><label htmlFor="i-id">Model id</label><input id="i-id" className="input" value={modelId} onChange={(e) => setModelId(e.target.value)} pattern="[a-z][a-z0-9_]{1,62}" /></div>
        <div className="field"><label htmlFor="i-name">Name</label><input id="i-name" className="input" value={name} onChange={(e) => setName(e.target.value)} /></div>
        <div className="field"><label htmlFor="i-src">Data source</label>
          <select id="i-src" className="input" value={src} onChange={(e) => setSrc(e.target.value)}><option value="">— choose —</option>
            {sources.data?.data_sources.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></div>
      </div>
      <div className="field"><label htmlFor="i-file">File (.ossie.yaml or .json)</label>
        <input id="i-file" type="file" accept=".yaml,.yml,.json" onChange={async (e) => { const f = e.target.files?.[0]; if (f) setText(await f.text()); }} /></div>
      <textarea className="input mono" rows={6} aria-label="Ossie document" placeholder="…or paste the document" value={text} onChange={(e) => setText(e.target.value)} />
      {imp.error && <div className="notice fail" role="alert">{(imp.error as ApiError).message}</div>}
      <div className="row"><button className="btn primary" disabled={!text || !modelId || !src || imp.isPending} onClick={() => imp.mutate()}><Upload size={16} /> Validate and publish</button>
        <span className="faint" style={{ fontSize: 12 }}>Validated with Helios against the Ossie schema before anything is written; becomes the active revision.</span></div>
    </div>
  );
}

export default function Registry() {
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/me") });
  const list = useQuery({ queryKey: ["reg-models"], queryFn: () => api.get<RegistryModel[]>("/api/registry/models") });
  const model = params.get("model");
  useEffect(() => { if (!model && list.data?.length) setParams({ model: list.data[0].id }, { replace: true }); }, [model, list.data, setParams]);
  const detail = useQuery({ queryKey: ["reg", model], enabled: !!model, queryFn: () => api.get<RegistryDetail>(`/api/registry/models/${model}`) });
  const [view, setView] = useState<{ rev: string | null; fmt: "yaml" | "json" }>({ rev: null, fmt: "yaml" });
  const [cmp, setCmp] = useState<{ a: string; b: string } | null>(null);
  const [showImport, setShowImport] = useState(false);
  const [confirmRev, setConfirmRev] = useState<string | null>(null);
  const doc = useQuery({ queryKey: ["reg-doc", model, view], enabled: !!model, queryFn: async () => {
    const r = await fetch(`/api/registry/models/${model}/document?format=${view.fmt}${view.rev ? `&revision=${view.rev}` : ""}`);
    if (!r.ok) throw new ApiError(r.status, await r.text());
    return r.text();
  } });
  const valid = useQuery({ queryKey: ["reg-valid", model, view.rev], enabled: !!model, queryFn: () => api.get<{ valid: boolean; errors: string[]; warnings: string[] }>(`/api/registry/models/${model}/validate${view.rev ? `?revision=${view.rev}` : ""}`) });
  const diff = useQuery({ queryKey: ["reg-diff", model, cmp], enabled: !!cmp, queryFn: () => api.get<ModelDiff>(`/api/registry/models/${model}/diff?a=${cmp!.a}&b=${cmp!.b}`) });
  const activate = useMutation({
    mutationFn: (rev: string) => api.post(`/api/registry/models/${model}/activate`, { revision_id: rev, expected_sequence: detail.data?.active_sequence ?? null }),
    onSuccess: () => { toast("Activated. Queries and agents now use this revision."); qc.invalidateQueries(); },
    onError: (e) => toast((e as Error).message),
  });
  const canPublish = me.data?.roles.some((r) => r === "reviewer" || r === "admin");
  const d = detail.data;
  return (
    <div className="page wide">
      <PageHead eyebrow="Model registry" title="Published semantic models"
        actions={canPublish && <button className="btn" onClick={() => setShowImport((s) => !s)}><Upload size={16} /> Import Ossie</button>}>
        Every revision is an immutable, hash-verified Apache Ossie artifact in Helios's store. The active revision is what
        queries and agents use; rolling back is a new, recorded activation of an earlier revision.
      </PageHead>
      {showImport && <ImportDialog onDone={() => { setShowImport(false); qc.invalidateQueries(); }} />}
      {list.isLoading ? <Loading /> : list.error ? <ErrorState error={list.error} /> : !list.data!.length ? <Empty title="No models yet" action={<div className="row wrap" style={{ gap: 8, justifyContent: "center" }}><Link className="btn primary" to="/sources">Install a demo pack</Link><Link className="btn" to="/discovery">Discover from your tables</Link></div>}>Publish from the review studio, import an Ossie file, or start from a demo pack.</Empty> : (
        <div className="reg-grid">
          <nav className="stack tight" aria-label="Models">
            {list.data!.map((m) => (
              <button key={m.id} className={`model-card${m.id === model ? " on" : ""}`} onClick={() => { setParams({ model: m.id }); setView({ rev: null, fmt: "yaml" }); setCmp(null); }}>
                <div className="row"><b className="spacer" style={{ textAlign: "left" }}>{m.name}</b><StatusBadge status={m.status === "published" ? "ok" : "skipped"}>{m.status}</StatusBadge></div>
                <span className="faint mono" style={{ fontSize: 11 }}>{m.id}</span>
                {m.counts && <span className="facts" style={{ fontSize: 12 }}><span><b>{m.counts.datasets}</b> datasets</span><span><b>{m.counts.metrics}</b> metrics</span><span><b>{m.revisions}</b> rev.</span></span>}
                {m.products.length > 0 && <span className="row wrap" style={{ gap: 4 }}>{m.products.map((p) => <span key={p.id} className="badge accent">{p.name}</span>)}</span>}
              </button>))}
          </nav>
          {detail.isLoading ? <Loading lines={6} /> : detail.error ? <ErrorState error={detail.error} /> : d && (
            <div className="stack">
              <div className="card stack">
                <div className="row wrap">
                  <div><h2>{d.model.name}</h2><p className="muted" style={{ fontSize: 13, maxWidth: 760 }}>{d.model.description}</p></div>
                  <div className="spacer" />
                  <Link className="btn sm" to={`/explorer?model=${d.model.id}`}><Network size={14} /> Graph</Link>
                  <a className="btn sm" href={`/api/registry/models/${d.model.id}/document?format=yaml&download=true`}><Download size={14} /> YAML</a>
                  <a className="btn sm" href={`/api/registry/models/${d.model.id}/document?format=json&download=true`}><Download size={14} /> JSON</a>
                </div>
                <div className="timeline" aria-label="Revision history">
                  {d.revisions.map((r, i) => (
                    <div key={r.id} className={`tl-item${r.active ? " active" : ""}`}>
                      <span className="tl-dot" aria-hidden />
                      <div className="tl-body">
                        <div className="row wrap" style={{ gap: 8 }}>
                          <span className="mono">{r.id.slice(0, 12)}</span>
                          {r.active && <span className="badge ok"><CheckCircle2 size={12} /> active</span>}
                          <span className="badge">{r.source}</span>
                          <span className="faint" style={{ fontSize: 12 }}>{timeAgo(r.published_at)} · {r.published_by ?? "—"} · Ossie {r.ossie_version}</span>
                        </div>
                        <div className="row wrap" style={{ gap: 6, marginTop: 6 }}>
                          <button className="btn sm ghost" onClick={() => setView({ rev: r.id, fmt: view.fmt })}>Inspect</button>
                          {i < d.revisions.length - 1 && <button className="btn sm ghost" onClick={() => setCmp({ a: d.revisions[i + 1].id, b: r.id })}><GitCompare size={13} /> Compare with previous</button>}
                          {!r.active && canPublish && (confirmRev === r.id
                            ? <><button className="btn sm primary" disabled={activate.isPending} onClick={() => { activate.mutate(r.id); setConfirmRev(null); }}>Confirm: queries and agents switch to it</button><button className="btn sm ghost" onClick={() => setConfirmRev(null)}>Cancel</button></>
                            : <button className="btn sm" onClick={() => setConfirmRev(r.id)}><RotateCcw size={13} /> Activate</button>)}
                        </div>
                      </div>
                    </div>))}
                </div>
                {d.activations.length > 1 && <details><summary className="muted" style={{ cursor: "pointer", fontSize: 13 }}><History size={13} aria-hidden /> Activation log ({d.activations.length})</summary>
                  <ul className="events">{d.activations.map((a) => <li key={a.sequence}>#{a.sequence} <span className="mono">{a.revision_id.slice(0, 12)}</span> by {a.by ?? "system"} · {timeAgo(a.at)}{a.previous && <> (was <span className="mono">{a.previous.slice(0, 8)}</span>)</>}</li>)}</ul></details>}
              </div>
              {cmp && <div className="card stack"><div className="row"><h3>Changes <span className="mono faint" style={{ fontSize: 12 }}>{cmp.a.slice(0, 8)} → {cmp.b.slice(0, 8)}</span></h3><div className="spacer" /><button className="btn sm ghost" onClick={() => setCmp(null)}>Close</button></div>
                {diff.isLoading ? <Loading /> : diff.error ? <ErrorState error={diff.error} /> : <DiffView d={diff.data!} />}</div>}
              <div className="card stack">
                <div className="row wrap">
                  <h3>Document <span className="faint mono" style={{ fontSize: 12 }}>{view.rev ? view.rev.slice(0, 12) : "active"}</span></h3>
                  <div className="spacer" />
                  {valid.data && (valid.data.valid ? <StatusBadge status="ok">valid Ossie{valid.data.warnings.length ? ` · ${valid.data.warnings.length} warnings` : ""}</StatusBadge> : <StatusBadge status="failed">invalid</StatusBadge>)}
                  <div className="seg" role="group" aria-label="Format">
                    <button className={view.fmt === "yaml" ? "on" : ""} onClick={() => setView({ ...view, fmt: "yaml" })}>YAML</button>
                    <button className={view.fmt === "json" ? "on" : ""} onClick={() => setView({ ...view, fmt: "json" })}>JSON</button>
                  </div>
                </div>
                {valid.data && (valid.data.errors.length > 0 || valid.data.warnings.length > 0) && (
                  <ul className="events">{valid.data.errors.map((e) => <li key={e} style={{ color: "var(--fail)" }}>{e}</li>)}{valid.data.warnings.map((w) => <li key={w} className="warning">{w}</li>)}</ul>)}
                {doc.isLoading ? <Loading lines={8} /> : doc.error ? <ErrorState error={doc.error} /> : <CodeView text={doc.data!} lang={view.fmt} />}
              </div>
            </div>)}
        </div>)}
    </div>
  );
}
