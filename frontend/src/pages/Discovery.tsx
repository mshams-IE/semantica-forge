import { hintsFor } from "../lib/hints";
import { useEffect, useMemo, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Network, Play, RotateCw, ShieldCheck, Sparkles, StopCircle } from "lucide-react";
import { api, ApiError, type DiscoveryRun, type JobSummary, type Sources } from "../lib/api";
import { Empty, ErrorState, Loading, PageHead, StatusBadge, timeAgo, useToast } from "../components/ui";

interface Status { llm_ready: boolean; llm: { provider: string | null; model: string | null }; max_tables: number; max_profile_rows: number; }

const STAGES = ["harvest", "profile", "propose", "review", "publish"];
const STATUS_STAGE: Record<string, number> = { created: 0, harvested: 1, profiled: 2, proposed: 3, published: 5, failed: -1 };

function StageTrack({ run }: { run: DiscoveryRun }) {
  const reached = STATUS_STAGE[run.status] ?? 0;
  return (
    <ol className="stage-track" aria-label="Discovery stages">
      {STAGES.map((s, i) => (
        <li key={s} className={i < reached ? "done" : i === reached && run.status !== "failed" ? "current" : ""}>{s}</li>
      ))}
    </ol>
  );
}

function NewRun({ status, preset }: { status: Status; preset: string[] }) {
  const qc = useQueryClient();
  const toast = useToast();
  const sources = useQuery({ queryKey: ["sources"], queryFn: () => api.get<Sources>("/api/sources") });
  const [sourceId, setSourceId] = useState("");
  const [db, setDb] = useState("");
  const [tables, setTables] = useState<string[]>(preset);
  const [modelId, setModelId] = useState("");
  const [modelName, setModelName] = useState("");
  const [domain, setDomain] = useState("");
  const [objective, setObjective] = useState("");
  const source = sources.data?.data_sources.find((d) => d.id === sourceId);
  const dbs = useQuery({ queryKey: ["dbs", source?.connection], enabled: !!source, queryFn: () => api.get<string[]>(`/api/sources/${source!.connection}/databases`) });
  const tbls = useQuery({ queryKey: ["tables", source?.connection, db], enabled: !!source && !!db, queryFn: () => api.get<string[]>(`/api/sources/${source!.connection}/tables?database=${encodeURIComponent(db)}`) });
  useEffect(() => { if (!sourceId && sources.data?.data_sources.length) setSourceId(sources.data.data_sources[0].id); }, [sources.data, sourceId]);
  useEffect(() => { if (preset.length && !db) setDb(preset[0].split(".")[0]); }, [preset, db]);
  const start = useMutation({
    mutationFn: () => api.post<{ run_id: string; job: string }>("/api/discovery/runs", { data_source_id: sourceId, databases: db ? [db] : [], tables, model_id: modelId, model_name: modelName, objective, domain }),
    onSuccess: (r) => { toast(`Discovery started: run ${r.run_id}`); qc.invalidateQueries({ queryKey: ["runs"] }); },
  });
  const hint = hintsFor(db, source?.name);
  const toggle = (t: string) => setTables((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]));
  if (sources.isLoading) return <Loading />;
  if (!sources.data?.data_sources.length) return <Empty title="No data sources yet">Register a source in Data sources first, or try discovery on the synthetic packs in the Demo workspace.</Empty>;
  return (
    <form className="card stack" onSubmit={(e) => { e.preventDefault(); start.mutate(); }} aria-labelledby="new-run">
      <h2 id="new-run">New discovery</h2>
      <div className="form-grid">
        <div className="field"><label htmlFor="d-src">Data source</label>
          <select id="d-src" className="input" value={sourceId} onChange={(e) => { setSourceId(e.target.value); setDb(""); setTables([]); }}>
            {sources.data.data_sources.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select></div>
        <div className="field"><label htmlFor="d-db">Database</label>
          <select id="d-db" className="input" value={db} onChange={(e) => { setDb(e.target.value); setTables([]); }}>
            <option value="">— choose —</option>{dbs.data?.map((d) => <option key={d} value={d}>{d}</option>)}
          </select></div>
        <div className="field"><label htmlFor="d-mid">Model id</label>
          <input id="d-mid" className="input" required pattern="[a-z][a-z0-9_]{1,62}" placeholder={hint.id} value={modelId} onChange={(e) => setModelId(e.target.value)} />
          <span className="help">Lower case, digits and _. An existing id adds a new revision.</span></div>
        <div className="field"><label htmlFor="d-mname">Model name</label>
          <input id="d-mname" className="input" placeholder={hint.name} value={modelName} onChange={(e) => setModelName(e.target.value)} /></div>
        <div className="field"><label htmlFor="d-dom">Business domain</label>
          <input id="d-dom" className="input" placeholder={hint.domain} value={domain} onChange={(e) => setDomain(e.target.value)} /></div>
        <div className="field" style={{ gridColumn: "1 / -1" }}><label htmlFor="d-obj">Data product objective</label>
          <textarea id="d-obj" className="input" rows={2} placeholder={hint.objective} value={objective} onChange={(e) => setObjective(e.target.value)} />
          <span className="help">Given to the LLM as trusted context. Metadata from the warehouse is always treated as untrusted data.</span></div>
      </div>
      {db && (
        <fieldset className="table-pick">
          <legend>Tables <span className="faint">({tables.length} selected, at most {status.max_tables}; none = all in {db})</span></legend>
          {tbls.isLoading ? <Loading lines={2} /> : tbls.error ? <ErrorState error={tbls.error} /> : !tbls.data?.length ? (
            <div className="notice warn" role="alert"><b>No tables found in {db}.</b> Discovery would have nothing to read. Check the database name, or that the
              connection's account (or yours, with delegated identity) is allowed to list its tables in Ranger.</div>
          ) : (
            <div className="chips">
              {tbls.data!.map((t) => { const full = `${db}.${t}`; return (
                <label key={t} className={`chip${tables.includes(full) ? " on" : ""}`}><input type="checkbox" checked={tables.includes(full)} onChange={() => toggle(full)} />{t}</label>); })}
            </div>)}
        </fieldset>
      )}
      {start.error && <div className="notice fail" role="alert">{(start.error as ApiError).message}</div>}
      <div className="row"><button className="btn primary" disabled={!sourceId || !db || !modelId || start.isPending || (!!tbls.data && !tbls.data.length)}><Play size={16} /> Start discovery</button>
        {!status.llm_ready && <span className="muted" style={{ fontSize: 13 }}>No LLM connected: the run will harvest and profile, then wait for one.</span>}</div>
    </form>
  );
}

function RunCard({ run }: { run: DiscoveryRun }) {
  const qc = useQueryClient();
  const toast = useToast();
  const job = useQuery({
    queryKey: ["job", run.job_id], enabled: !!run.job_id, queryFn: () => api.get<JobSummary>(`/api/jobs/${run.job_id}`),
    refetchInterval: (q) => (["queued", "running"].includes(q.state.data?.status ?? "") ? 1000 : false),
  });
  const running = ["queued", "running"].includes(job.data?.status ?? "");
  useEffect(() => { if (job.data && !running) qc.invalidateQueries({ queryKey: ["runs"] }); }, [job.data?.status]); // eslint-disable-line react-hooks/exhaustive-deps
  const resume = useMutation({
    mutationFn: (body: object) => api.post<{ job: string }>(`/api/discovery/runs/${run.id}/resume`, body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["runs"] }); toast("Resumed"); },
    onError: (e) => toast((e as Error).message),
  });
  const cancel = useMutation({ mutationFn: () => api.post(`/api/jobs/${run.job_id}/cancel`), onSuccess: () => toast("Cancellation requested; it stops after the current stage.") });
  const s = run.summary;
  return (
    <article className="card stack" aria-label={`Run ${run.id}`}>
      <div className="row wrap">
        <div><h3>{run.model_id}</h3><div className="faint mono" style={{ fontSize: 12 }}>run {run.id} · {run.created_by} · {timeAgo(run.created_at)}</div></div>
        <div className="spacer" />
        <StatusBadge status={run.status === "failed" ? "failed" : run.status === "published" ? "ok" : s.held || s.awaiting ? "warning" : running ? "skipped" : "ok"}>
          {running ? `running · ${job.data?.stage ?? ""}` : run.status}
        </StatusBadge>
      </div>
      <StageTrack run={run} />
      {running && <div className="meter" aria-label="progress"><span style={{ width: `${Math.round((job.data?.progress ?? 0) * 100)}%` }} /></div>}
      {(run.domain || run.objective) && <p className="muted" style={{ fontSize: 13 }}>{run.domain && <b>{run.domain}. </b>}{run.objective}</p>}
      <div className="facts">
        {s.harvest && <span><b>{s.harvest.tables}</b> tables · <b>{s.harvest.columns}</b> columns · <b>{s.harvest.rows.toLocaleString()}</b> rows</span>}
        {s.profile && <span><b>{s.profile.relationships}</b> verified joins · <b>{s.profile.suggested}</b> suggested · <b>{s.profile.keys}</b> keys</span>}
        {s.profile?.scout && <span>key scout: <b>+{s.profile.scout.relationships_added}</b> joins in {s.profile.scout.pairs_checked} checks</span>}
        {s.propose && <span><b>{Object.values(s.propose).reduce((a, c) => a + Object.values(c).reduce((x, y) => x + y, 0), 0)}</b> proposals</span>}
        {run.published_revision && <span>published <span className="mono">{run.published_revision.slice(0, 10)}</span></span>}
      </div>
      {s.held && (
        <div className="notice warn" role="alert"><AlertTriangle size={16} aria-hidden />
          <div className="spacer">Held before profiling: {s.held.tables.join(", ")} exceed {s.held.limit.toLocaleString()} rows. Helios profiles whole tables.</div>
          <button className="btn sm" onClick={() => resume.mutate({ exclude: s.held!.tables })}>Exclude and continue</button>
          <button className="btn sm ghost" onClick={() => resume.mutate({ allow_large: true })}>Allow full scan</button>
        </div>)}
      {s.awaiting === "llm" && <div className="notice info"><Sparkles size={16} aria-hidden /><div className="spacer">Profiled with real evidence. Connect an LLM, then resume to draft proposals.</div>
        <button className="btn sm" onClick={() => resume.mutate({})}><RotateCw size={14} /> Resume</button></div>}
      {job.data?.status === "failed" && <div className="notice fail"><div className="spacer">{job.data.error}</div><button className="btn sm" onClick={() => resume.mutate({})}><RotateCw size={14} /> Resume from last stage</button></div>}
      {job.data?.status === "interrupted" && <div className="notice warn"><div className="spacer">Interrupted by a restart.</div><button className="btn sm" onClick={() => resume.mutate({})}><RotateCw size={14} /> Resume</button></div>}
      {job.data?.events && job.data.events.length > 0 && (
        <details><summary className="muted" style={{ cursor: "pointer", fontSize: 13 }}>Activity ({job.data.events.length})</summary>
          <ul className="events">{job.data.events.map((e, i) => <li key={i} className={e.level}><span className="faint mono">{new Date(e.at).toLocaleTimeString()}</span> {e.message}</li>)}</ul>
        </details>)}
      <div className="row wrap">
        <Link className="btn sm" to={`/explorer?run=${run.id}`}><Network size={14} /> Explore graph</Link>
        {["proposed", "published"].includes(run.status) && <Link className="btn sm primary" to={`/review?run=${run.id}`}><ShieldCheck size={14} /> Review</Link>}
        {running && <button className="btn sm ghost" onClick={() => cancel.mutate()}><StopCircle size={14} /> Cancel</button>}
      </div>
    </article>
  );
}

export default function Discovery() {
  const loc = useLocation();
  const preset = useMemo(() => new URLSearchParams(loc.search).get("tables")?.split(",").filter(Boolean) ?? [], [loc.search]);
  const status = useQuery({ queryKey: ["disc-status"], queryFn: () => api.get<Status>("/api/discovery/status") });
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api.get<DiscoveryRun[]>("/api/discovery/runs"), refetchInterval: 5000 });
  return (
    <div className="page">
      <PageHead eyebrow="AI semantic discovery" title="Discover the semantics of your data">
        Helios harvests metadata and glossary terms, profiles the data, verifies keys and joins against real values, and
        proposes descriptions, roles, joins and metrics with your LLM. Nothing is published until a person reviews it.
      </PageHead>
      {status.data && (status.data.llm_ready
        ? <div className="notice ok"><Sparkles size={16} aria-hidden />Proposals use <b>&nbsp;{status.data.llm.model ?? "the configured model"}</b>. Confidence is evidence for the reviewer, not proof.</div>
        : <div className="notice warn"><AlertTriangle size={16} aria-hidden />No LLM is connected. Harvest, profiling and relationship verification still run; proposals wait for an endpoint (<Link to="/admin">Admin and settings</Link>).</div>)}
      {runs.error instanceof ApiError && runs.error.status === 403 ? <ErrorState error={runs.error} /> : (
        <div className="split">
          {status.data ? <NewRun status={status.data} preset={preset} /> : <Loading />}
          <section className="stack" aria-label="Discovery runs">
            <h2>Runs</h2>
            {runs.isLoading ? <Loading /> : runs.error ? <ErrorState error={runs.error} /> : runs.data!.length === 0 ? <Empty title="No discovery runs yet" /> :
              runs.data!.map((r) => <RunCard key={r.id} run={r} />)}
          </section>
        </div>)}
    </div>
  );
}
