import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Database, FlaskConical, RotateCcw, Table2, Trash2 } from "lucide-react";
import { api, type DemoPack, type JobSummary, type Me, type Sources } from "../lib/api";
import { useSwitchWorkspace, useWorkspace } from "../components/Workspace";
import { Empty, ErrorState, Loading, PageHead, StatusBadge, useToast } from "../components/ui";
import { ConnectionMap } from "../components/ConnectionMap";

export function useJob(id: string | null, onDone?: (j: JobSummary) => void) {
  const q = useQuery({
    queryKey: ["job", id], enabled: !!id, queryFn: () => api.get<JobSummary>(`/api/jobs/${id}`),
    refetchInterval: (query) => (["succeeded", "failed", "cancelled", "interrupted"].includes(query.state.data?.status ?? "") ? false : 800),
  });
  const status = q.data?.status;
  useEffect(() => { if (q.data && status && ["succeeded", "failed"].includes(status)) onDone?.(q.data); }, [status]); // eslint-disable-line react-hooks/exhaustive-deps
  return q.data;
}

/** Demo packs belong to the Demo workspace. From Live, this offers the way there. */
export function DemoPacks() {
  const ws = useWorkspace();
  const sw = useSwitchWorkspace();
  if (ws.isLoading) return <Loading />;
  if (ws.data?.current !== "demo") {
    const canOpen = ws.data?.available.includes("demo");
    return (
      <div className="card row wrap" style={{ gap: 14 }}>
        <FlaskConical size={22} aria-hidden style={{ color: "var(--accent-text)" }} />
        <div className="spacer stack tight" style={{ minWidth: 260 }}>
          <b>Demo packs live in the Demo workspace</b>
          <span className="muted" style={{ fontSize: 13.5 }}>
            Synthetic refinery and telecom data with curated models, products and checks, kept completely apart from your live
            connections. {ws.data && ws.data.demo.packs.length > 0 ? `Installed: ${ws.data.demo.packs.join(", ")}.` : ""}
            {!canOpen && " Ask an administrator for the Demo presenter role to open it."}
          </span>
        </div>
        {canOpen && <button className="btn primary" disabled={sw.isPending} onClick={() => sw.mutate("demo")}>Open the Demo workspace</button>}
      </div>);
  }
  return <DemoPackInstaller />;
}

function DemoPackInstaller() {
  const qc = useQueryClient();
  const toast = useToast();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/me") });
  const packs = useQuery({ queryKey: ["packs"], queryFn: () => api.get<DemoPack[]>("/api/demo/packs") });
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, (j) => {
    qc.invalidateQueries();
    toast(j.status === "succeeded" ? `Demo pack ready: model ${String(j.result.model)} published.` : `Demo install failed: ${j.error}`);
  });
  const install = useMutation({ mutationFn: (id: string) => api.post<{ job: string }>(`/api/demo/packs/${id}/install`), onSuccess: (r) => setJobId(r.job) });
  const [confirm, setConfirm] = useState<"reset" | "remove" | null>(null);
  const reset = useMutation({ mutationFn: () => api.post<{ job: string }>("/api/workspace/demo/reset", {}),
    onSuccess: async (r) => { setConfirm(null); await qc.resetQueries(); setJobId(r.job); toast("Demo is being rebuilt from clean packs."); } });
  const remove = useMutation({ mutationFn: () => api.post<{ removed: string[] }>("/api/workspace/demo/remove"),
    onSuccess: async (r) => { setConfirm(null); await qc.resetQueries(); toast(`Demo emptied (${r.removed.join(", ") || "nothing installed"}). Live is unchanged.`); } });
  const isAdmin = me.data?.roles.includes("admin");
  if (packs.isLoading) return <Loading />;
  if (packs.error) return <ErrorState error={packs.error} />;
  return (
    <div className="stack">
    {isAdmin && (
      <div className="card row wrap" style={{ gap: 10 }}>
        <div className="spacer stack tight" style={{ minWidth: 240 }}>
          <b>Demo housekeeping</b>
          <span className="muted" style={{ fontSize: 13 }}>Reset before a presentation to start from clean packs; remove to empty Demo. Live is never touched.</span>
        </div>
        {confirm === null ? <>
          <button className="btn" onClick={() => setConfirm("reset")}><RotateCcw size={15} /> Reset demo</button>
          <button className="btn ghost" onClick={() => setConfirm("remove")}><Trash2 size={15} /> Remove demo data</button>
        </> : <>
          <span style={{ fontSize: 13 }}>{confirm === "reset" ? "Delete everything in Demo and reinstall the packs?" : "Delete everything in Demo, including tokens made there?"}</span>
          <button className="btn primary" disabled={reset.isPending || remove.isPending} onClick={() => (confirm === "reset" ? reset.mutate() : remove.mutate())}>
            {confirm === "reset" ? "Yes, reset" : "Yes, remove"}</button>
          <button className="btn ghost" onClick={() => setConfirm(null)}>Cancel</button>
        </>}
        {(reset.error || remove.error) && <span className="fail-text" style={{ fontSize: 13 }}>{((reset.error || remove.error) as Error).message}</span>}
      </div>)}
    <div className="grid two">
      {packs.data!.map((p) => (
        <div className="card stack" key={p.id}>
          <div className="row"><FlaskConical size={18} aria-hidden style={{ color: "var(--accent-text)" }} /><h3>{p.title}</h3><span className="badge">{p.industry}</span>
            <div className="spacer" />{p.installed && <StatusBadge status="ok">Installed</StatusBadge>}</div>
          <p className="muted">{p.description}</p>
          <p className="faint" style={{ fontSize: 12 }}>Synthetic data in DuckDB with a curated reference model, clearly labelled as demo content.</p>
          <div className="row">
            <button className="btn primary" disabled={install.isPending || (job && job.status === "running")} onClick={() => install.mutate(p.id)}>
              {p.installed ? "Reinstall model" : "Install demo pack"}
            </button>
            {job && <span className="muted" aria-live="polite">{job.status === "running" || job.status === "queued" ? `Working: ${job.stage ?? "starting"}…` : job.status}</span>}
          </div>
        </div>
      ))}
    </div>
    </div>
  );
}

export default function DataSources() {
  const q = useQuery({ queryKey: ["sources"], queryFn: () => api.get<Sources>("/api/sources") });
  const [conn, setConn] = useState<string | null>(null);
  const [db, setDb] = useState<string | null>(null);
  const [table, setTable] = useState<string | null>(null);
  const dbs = useQuery({ queryKey: ["dbs", conn], enabled: !!conn, queryFn: () => api.get<string[]>(`/api/sources/${conn}/databases`) });
  const tables = useQuery({ queryKey: ["tables", conn, db], enabled: !!conn && !!db, queryFn: () => api.get<string[]>(`/api/sources/${conn}/tables?database=${encodeURIComponent(db!)}`) });
  const cols = useQuery({ queryKey: ["cols", conn, db, table], enabled: !!table, queryFn: () => api.get<{ name: string; type: string; comment?: string }[]>(`/api/sources/${conn}/columns?database=${encodeURIComponent(db!)}&table=${encodeURIComponent(table!)}`) });

  return (
    <div className="page">
      <PageHead eyebrow="Data sources" title="Connections and datasets">
        Engines come from Helios plugins: Impala for Cloudera Data Warehouse (Iceberg tables), DuckDB for demo packs. Schema
        browsing runs as the service identity, so it is limited to modelers and reviewers.
      </PageHead>
      <section className="card" aria-labelledby="map-title">
        <div className="card-head"><h2 id="map-title">Connection map</h2></div>
        <ConnectionMap />
      </section>
      {q.isLoading ? <Loading /> : q.error ? <ErrorState error={q.error} retry={() => q.refetch()} /> : (
        <>
          <section className="card flush">
            <div className="card-head" style={{ padding: "18px 20px 0" }}><h2>Connections</h2></div>
            {q.data!.connections.length === 0 ? <Empty title="No connections" icon={<Database size={22} />}>Configure Impala in Admin and settings. Demo packs live in the Demo workspace, below.</Empty> : (
              <div className="table-wrap"><table className="data">
                <thead><tr><th>Connection</th><th>Engine</th><th>Caller identity</th><th>Helios data sources</th><th /></tr></thead>
                <tbody>{q.data!.connections.map((c) => (
                  <tr key={c.name}><td><b>{c.name}</b> {c.demo && <span className="badge warn">demo</span>}</td><td>{c.engine}</td>
                    <td>{c.identity === "service" ? <StatusBadge status={c.demo ? "skipped" : "warning"}>service identity</StatusBadge> : <StatusBadge status="ok">{c.identity}</StatusBadge>}</td>
                    <td>{q.data!.data_sources.filter((d) => d.connection === c.name).map((d) => d.name).join(", ") || "—"}</td>
                    <td><button className="btn sm" onClick={() => { setConn(c.name); setDb(null); setTable(null); }}>Browse <ChevronRight size={14} /></button></td></tr>))}
                </tbody></table></div>
            )}
          </section>
          {conn && (
            <section className="card" aria-label="Schema browser">
              <div className="card-head"><h2>Schema · {conn}</h2></div>
              <div className="grid" style={{ gridTemplateColumns: "minmax(180px,1fr) minmax(220px,1.2fr) minmax(300px,2fr)" }}>
                <div className="stack tight"><b className="muted">Databases</b>
                  {dbs.isLoading ? <Loading /> : dbs.error ? <ErrorState error={dbs.error} /> : dbs.data!.map((d) => (
                    <button key={d} className={`btn sm ${db === d ? "primary" : "ghost"}`} style={{ justifyContent: "flex-start" }} onClick={() => { setDb(d); setTable(null); }}><Database size={14} />{d}</button>))}
                </div>
                <div className="stack tight"><b className="muted">Tables</b>
                  {!db ? <span className="faint">Pick a database</span> : tables.isLoading ? <Loading /> : tables.error ? <ErrorState error={tables.error} /> : tables.data!.map((t) => (
                    <button key={t} className={`btn sm ${table === t ? "primary" : "ghost"}`} style={{ justifyContent: "flex-start" }} onClick={() => setTable(t)}><Table2 size={14} />{t}</button>))}
                </div>
                <div className="stack tight"><b className="muted">Columns</b>
                  {!table ? <span className="faint">Pick a table</span> : cols.isLoading ? <Loading /> : cols.error ? <ErrorState error={cols.error} /> : (
                    <table className="data"><tbody>{cols.data!.map((c) => <tr key={c.name}><td className="mono">{c.name}</td><td className="faint mono">{c.type}</td></tr>)}</tbody></table>)}
                </div>
              </div>
            </section>
          )}
          <section className="stack" data-tour="demo-packs">
            <h2>Demo packs</h2>
            <DemoPacks />
          </section>
        </>
      )}
    </div>
  );
}
