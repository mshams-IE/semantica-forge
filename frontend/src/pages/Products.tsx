import { hintsFor } from "../lib/hints";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight, Bot, Boxes, CheckCircle2, CircleDashed, Clock, Copy, Download, FileCode2, GitCompare, LayoutDashboard, Plus,
  Search, ShieldCheck, Sparkles, Trash2, Users,
} from "lucide-react";
import { api, ApiError, type CatalogEntry, type Me, type ModelSummary, type Product, type ProductSpec } from "../lib/api";
import { CodeView } from "../components/CodeView";
import { Lifecycle, Ring } from "../components/Lifecycle";
import { Empty, ErrorState, Loading, PageHead, StatusBadge, timeAgo, useToast } from "../components/ui";

const CONSUMERS: Record<string, { label: string; icon: typeof Bot }> = {
  ai_agents: { label: "AI agents", icon: Bot }, bi_dashboards: { label: "BI dashboards", icon: LayoutDashboard },
  notebooks: { label: "Notebooks", icon: FileCode2 }, applications: { label: "Applications", icon: Boxes }, reports: { label: "Reports", icon: FileCode2 },
};
const DOMAIN_HUE = (d: string) => `hsl(${[...d].reduce((a, c) => a + c.charCodeAt(0), 0) % 360} 70% 60%)`;

// ---------------------------------------------------------------- catalog + workbench
export default function Products() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [tab, setTab] = useState<"catalog" | "workbench">(params.get("new") ? "workbench" : "catalog");
  const [q, setQ] = useState("");
  const catalog = useQuery({ queryKey: ["catalog", q], queryFn: () => api.get<CatalogEntry[]>(`/api/catalog${q ? `?q=${encodeURIComponent(q)}` : ""}`) });
  const all = useQuery({ queryKey: ["products", q], queryFn: () => api.get<Product[]>(`/api/products${q ? `?q=${encodeURIComponent(q)}` : ""}`) });
  return (
    <div className="page wide">
      <PageHead eyebrow="Data product factory" title="Governed data products"
        actions={<button className="btn primary" onClick={() => setTab("workbench")}><Plus size={16} /> New data product</button>}>
        Reusable products over approved semantic models: owned, versioned, with an Open Data Contract (ODCS v3).
        Publishing pins a model revision and freezes the contract; no data is copied.
      </PageHead>
      <div className="row wrap">
        <div className="tabs" role="tablist" style={{ borderBottom: 0 }}>
          <button role="tab" className="tab" aria-selected={tab === "catalog"} onClick={() => setTab("catalog")}>Catalog</button>
          <button role="tab" className="tab" aria-selected={tab === "workbench"} onClick={() => setTab("workbench")}>Workbench</button>
        </div>
        <div className="spacer" />
        <label className="search"><Search size={15} aria-hidden /><input aria-label="Search products" placeholder="Search products, metrics, owners" value={q} onChange={(e) => setQ(e.target.value)} /></label>
      </div>
      {tab === "catalog" ? (
        catalog.isLoading ? <Loading /> : catalog.error ? <ErrorState error={catalog.error} /> : catalog.data!.length === 0 ? (
          <Empty title="No published products yet" icon={<Boxes size={22} />} action={<div className="row wrap" style={{ gap: 8, justifyContent: "center" }}><button className="btn primary" onClick={() => setTab("workbench")}>Build one in the workbench</button><Link className="btn" to="/ask">Package an answer from Ask</Link></div>}>Products are governed, versioned answers to a business need, with a contract and quality rules.</Empty>
        ) : (
          <div className="catalog">
            {catalog.data!.map((c, i) => (
              <button key={c.id} className="pcard" style={{ ["--hue" as string]: DOMAIN_HUE(c.domain || c.id), animationDelay: `${i * 60}ms` }} onClick={() => nav(`/products/${c.id}`)}>
                <div className="row"><span className="pdomain">{c.domain || "—"}</span><div className="spacer" /><span className={`badge ${c.status === "active" ? "ok" : c.status === "deprecated" ? "warn" : "accent"}`}>{c.status} · v{c.version}</span></div>
                <h3>{c.name}</h3>
                <p className="muted pcard-purpose">{c.purpose || "No purpose given."}</p>
                <div className="row wrap" style={{ gap: 5 }}>{c.metrics.slice(0, 4).map((m) => <span key={m} className="badge mono">{m}</span>)}{c.metrics.length > 4 && <span className="badge">+{c.metrics.length - 4}</span>}</div>
                <div className="pcard-foot">
                  <span><Users size={13} aria-hidden /> {c.owner || "—"}</span>
                  {c.freshness?.value && <span><Clock size={13} aria-hidden /> every {c.freshness.value}{c.freshness.unit}</span>}
                  <span className="spacer" />
                  {c.consumers.map((k) => { const C = CONSUMERS[k]; return C ? <C.icon key={k} size={15} aria-label={C.label} /> : null; })}
                </div>
              </button>))}
          </div>)
      ) : <Workbench products={all.data} loading={all.isLoading} error={all.error} />}
    </div>
  );
}

function Workbench({ products, loading, error }: { products?: Product[]; loading: boolean; error: unknown }) {
  const [params] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelSummary[]>("/api/models") });
  const presetModel = params.get("model") ?? "";
  const presetDs = useMemo(() => params.get("datasets")?.split(",").filter(Boolean) ?? [], [params]);
  const [form, setForm] = useState({ id: "", name: "", model_id: presetModel, domain: "", owner: "", steward: "", purpose: "" });
  const [datasets, setDatasets] = useState<string[]>(presetDs);
  useEffect(() => { if (!form.model_id && models.data?.length) setForm((f) => ({ ...f, model_id: models.data!.find((m) => m.status === "published")?.id ?? "" })); }, [models.data, form.model_id]);
  const graph = useQuery({ queryKey: ["graph", `model=${form.model_id}`], enabled: !!form.model_id, queryFn: () => api.get<{ nodes: { id: string; label: string; kind: string; metrics?: string[] }[] }>(`/api/explorer/graph?model=${form.model_id}`) });
  const model = models.data?.find((m) => m.id === form.model_id);
  const hint = hintsFor(form.model_id, model?.name);
  const create = useMutation({ mutationFn: () => api.post<Product>("/api/products", { ...form, datasets }), onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["products"] }); nav(`/products/${p.id}`); } });
  return (
    <div className="split">
      <form className="card stack" onSubmit={(e) => { e.preventDefault(); create.mutate(); }} aria-labelledby="np">
        <h2 id="np">New data product</h2>
        <div className="form-grid">
          <div className="field"><label htmlFor="p-model">Semantic model</label>
            <select id="p-model" className="input" value={form.model_id} onChange={(e) => { setForm({ ...form, model_id: e.target.value }); setDatasets([]); }}>
              {models.data?.filter((m) => m.status === "published").map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></div>
          <div className="field"><label htmlFor="p-id">Product id</label><input id="p-id" className="input" required pattern="[a-z][a-z0-9\-]{1,62}" placeholder={`${hint.id.replace(/_/g, "-")}-overview`} value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value })} /></div>
          <div className="field"><label htmlFor="p-name">Name</label><input id="p-name" className="input" placeholder={`${hint.name} overview`} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
          <div className="field"><label htmlFor="p-domain">Business domain</label><input id="p-domain" className="input" placeholder={hint.domain} value={form.domain} onChange={(e) => setForm({ ...form, domain: e.target.value })} /></div>
          <div className="field"><label htmlFor="p-owner">Owner</label><input id="p-owner" className="input" value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })} /></div>
          <div className="field"><label htmlFor="p-steward">Steward</label><input id="p-steward" className="input" value={form.steward} onChange={(e) => setForm({ ...form, steward: e.target.value })} /></div>
          <div className="field" style={{ gridColumn: "1 / -1" }}><label htmlFor="p-purpose">Purpose</label><textarea id="p-purpose" className="input" rows={2} value={form.purpose} onChange={(e) => setForm({ ...form, purpose: e.target.value })} /></div>
        </div>
        {graph.data && <fieldset className="table-pick"><legend>Datasets <span className="faint">({datasets.length || "all"} selected)</span></legend>
          <div className="chips">{graph.data.nodes.map((n) => <label key={n.id} className={`chip${datasets.includes(n.id) ? " on" : ""}`}><input type="checkbox" checked={datasets.includes(n.id)} onChange={() => setDatasets((d) => d.includes(n.id) ? d.filter((x) => x !== n.id) : [...d, n.id])} />{n.label}<span className="faint">· {n.kind}</span></label>)}</div>
          <span className="faint" style={{ fontSize: 12 }}>Metrics on the selected facts are included by default. Tip: lasso tables in the relationship explorer to start here.</span></fieldset>}
        {create.error && <div className="notice fail" role="alert">{(create.error as ApiError).message}</div>}
        <div className="row"><button className="btn primary" disabled={!form.id || !form.model_id || create.isPending}><Sparkles size={16} /> Create draft</button></div>
      </form>
      <section className="stack" aria-label="All products">
        <h2>All products</h2>
        {loading ? <Loading /> : error ? <ErrorState error={error} /> : !products?.length ? <Empty title="No products yet" icon={<Boxes size={22} />} action={<Link className="btn" to="/ask">Or package an answer from Ask</Link>}>Fill in the form, or ask a question and turn the answer into a product in one click.</Empty> : products.map((p) => (
          <Link key={p.id} to={`/products/${p.id}`} className="card prow">
            <div className="row"><b className="spacer">{p.name}</b><span className={`badge ${["published", "active"].includes(p.status) ? "ok" : p.status === "deprecated" ? "warn" : "accent"}`}>{p.status} · v{p.version}</span></div>
            <div className="faint" style={{ fontSize: 12 }}>{p.domain || "—"} · {p.model_id} · {p.spec.datasets.length} datasets · {p.spec.metrics.length} metrics · updated {timeAgo(p.updated_at)}</div>
            <Lifecycle status={p.status} />
          </Link>))}
      </section>
    </div>
  );
}

// ---------------------------------------------------------------- product detail
type Draft = { name?: string; domain?: string; owner?: string; steward?: string; spec?: Partial<ProductSpec> };
export function ProductDetail() {
  const { id } = useParams();
  const qc = useQueryClient();
  const nav = useNavigate();
  const toast = useToast();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/me") });
  const q = useQuery({ queryKey: ["product", id], queryFn: () => api.get<Product>(`/api/products/${id}`) });
  const [tab, setTab] = useState("definition");
  const [draft, setDraft] = useState<Draft>({});
  const [note, setNote] = useState("");
  const [cmp, setCmp] = useState<{ a: number; b: number } | null>(null);
  const [cloneId, setCloneId] = useState<string | null>(null);
  const p = q.data;
  const model = useQuery({ queryKey: ["graph", `model=${p?.model_id}`], enabled: !!p, queryFn: () => api.get<{ nodes: { id: string; label: string; kind: string; columns: { name: string }[]; metrics?: string[] }[] }>(`/api/explorer/graph?model=${p!.model_id}`) });
  const cmpQ = useQuery({ queryKey: ["pcmp", id, cmp], enabled: !!cmp, queryFn: () => api.get<{ spec_changes: Record<string, [unknown, unknown]>; contract_diff: string; model_revisions: string[] }>(`/api/products/${id}/compare?a=${cmp!.a}&b=${cmp!.b}`) });
  const mat = useQuery({ queryKey: ["mat", id, p?.row_version], enabled: tab === "materialization" && !!p, queryFn: () => api.get<{ enabled: boolean; sql: string | null; error?: string }>(`/api/products/${id}/materialization`) });
  const onOk = (np: Product) => { qc.setQueryData(["product", id], np); setDraft({}); qc.invalidateQueries({ queryKey: ["catalog"] }); qc.invalidateQueries({ queryKey: ["products"] }); };
  const onErr = (e: unknown) => { toast((e as Error).message); if (e instanceof ApiError && e.status === 409) qc.invalidateQueries({ queryKey: ["product", id] }); };
  const patch = useMutation({ mutationFn: (body: object) => fetchJson<Product>("PATCH", `/api/products/${id}`, { row_version: p!.row_version, ...body }), onSuccess: onOk, onError: onErr });
  const move = useMutation({ mutationFn: (to: string) => api.post<Product>(`/api/products/${id}/transition`, { row_version: p!.row_version, to, note }), onSuccess: (np) => { onOk(np); setNote(""); toast(`Now ${np.status}.`); }, onError: onErr });
  const newVersion = useMutation({ mutationFn: () => api.post<Product>(`/api/products/${id}/new-version`, { row_version: p!.row_version }), onSuccess: onOk, onError: onErr });
  const clone = useMutation({ mutationFn: (nid: string) => api.post<Product>(`/api/products/${id}/clone`, { id: nid }), onSuccess: (np) => nav(`/products/${np.id}`), onError: onErr });
  if (q.isLoading) return <div className="page"><Loading lines={8} /></div>;
  if (q.error) return <div className="page"><ErrorState error={q.error} /></div>;
  const spec = { ...p!.spec, ...(draft.spec ?? {}) } as ProductSpec;
  const editable = ["draft", "discovery", "review"].includes(p!.status);
  const readiness = (p!.checks ?? []).filter((c) => c.ok).length / Math.max(1, (p!.checks ?? []).length);
  const setSpec = (k: keyof ProductSpec, v: unknown) => setDraft((d) => ({ ...d, spec: { ...(d.spec ?? {}), [k]: v } }));
  const dirty = Object.keys(draft).length > 0;
  const isReviewer = me.data?.roles.some((r) => r === "reviewer" || r === "admin");
  const fields = (ds: string) => model.data?.nodes.find((n) => n.id === ds)?.columns.map((c) => c.name) ?? [];
  const allMetrics = model.data?.nodes.flatMap((n) => n.metrics ?? []) ?? [];
  return (
    <div className="page wide">
      <PageHead eyebrow={`Data product · ${p!.domain || "no domain"}`} title={p!.name}
        actions={<>
          <a className="btn sm" href={`/api/products/${id}/contract?format=yaml`}><Download size={14} /> ODCS YAML</a>
          <a className="btn sm" href={`/api/products/${id}/contract?format=json`}><Download size={14} /> JSON</a>
          {cloneId === null ? <button className="btn sm" onClick={() => setCloneId(`${id}-copy`)}><Copy size={14} /> Clone</button> : (
            <form className="row" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); clone.mutate(cloneId); }}>
              <input className="input" style={{ width: 200, minHeight: 30 }} aria-label="Id for the copy" value={cloneId} onChange={(e) => setCloneId(e.target.value)} />
              <button className="btn sm primary">Clone</button><button type="button" className="btn sm ghost" onClick={() => setCloneId(null)}>Cancel</button></form>)}
        </>}>
        {p!.spec.purpose || "Add a purpose so consumers know what this product is for."}
      </PageHead>
      <section className="card prod-head">
        <Ring value={readiness} label="Readiness" />
        <div className="stack tight spacer">
          <div className="row wrap" style={{ gap: 8 }}>
            <span className="badge accent">v{p!.version}</span><span className="badge">{p!.model_id}{p!.spec.pinned_revision ? ` @ ${p!.spec.pinned_revision.slice(0, 8)}` : " @ active"}</span>
            <span className="faint" style={{ fontSize: 12 }}>owner {p!.owner || "—"} · steward {p!.steward || "—"}</span>
          </div>
          <Lifecycle status={p!.status} />
        </div>
        <div className="stack tight" style={{ minWidth: 260 }}>
          <input className="input" placeholder="Note for this step (optional)" aria-label="Lifecycle note" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="row wrap" style={{ gap: 6 }}>
            {(p!.next ?? []).map((to) => <button key={to} className={`btn sm ${to === "draft" || to === "deprecated" ? "ghost" : "primary"}`} disabled={move.isPending || dirty || (["approved", "published", "active"].includes(to) && !isReviewer)} onClick={() => move.mutate(to)}>{to === "draft" ? "Return to draft" : <>Move to {to} <ArrowRight size={13} /></>}</button>)}
            {["published", "active", "deprecated"].includes(p!.status) && <button className="btn sm" onClick={() => newVersion.mutate()}>Start version {p!.version + 1}</button>}
          </div>
          {dirty && <span className="faint" style={{ fontSize: 12 }}>Save your changes before moving.</span>}
        </div>
      </section>
      <div className="checklist">{(p!.checks ?? []).map((c) => <span key={c.id} className={`check-pill${c.ok ? " ok" : ""}`}>{c.ok ? <CheckCircle2 size={13} /> : <CircleDashed size={13} />} {c.label}</span>)}</div>
      <div className="tabs" role="tablist">
        {[["definition", "Definition"], ["semantics", "Datasets and metrics"], ["quality", "Quality and rules"], ["sla", "SLA and access"], ["contract", "Contract"], ["versions", "Versions"], ["materialization", "Materialization"]].map(([k, l]) =>
          <button key={k} role="tab" className="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}
        <div className="spacer" />
        {dirty && <><button className="btn sm ghost" onClick={() => setDraft({})}>Discard</button><button className="btn sm primary" disabled={patch.isPending} onClick={() => patch.mutate({ ...draft })}>Save</button></>}
      </div>
      {!editable && tab !== "contract" && tab !== "versions" && <div className="notice info"><ShieldCheck size={16} aria-hidden /> This product is {p!.status}, so it is read-only. Start a new version to change it.</div>}
      <fieldset disabled={!editable} className="plain-fieldset">
        {tab === "definition" && (
          <div className="card form-grid">
            {(["name", "domain", "owner", "steward"] as const).map((k) => <div className="field" key={k}><label htmlFor={`d-${k}`}>{k}</label><input id={`d-${k}`} className="input" value={String((draft as Record<string, unknown>)[k] ?? p![k])} onChange={(e) => setDraft((d) => ({ ...d, [k]: e.target.value }))} /></div>)}
            {(["purpose", "usage", "limitations"] as const).map((k) => <div className="field" key={k} style={{ gridColumn: "1 / -1" }}><label htmlFor={`d-${k}`}>{k}</label><textarea id={`d-${k}`} className="input" rows={2} value={String(spec[k] ?? "")} onChange={(e) => setSpec(k, e.target.value)} /></div>)}
            <div className="field" style={{ gridColumn: "1 / -1" }}><label>Intended consumers</label>
              <div className="chips">{Object.entries(CONSUMERS).map(([k, c]) => <label key={k} className={`chip${spec.consumers.includes(k) ? " on" : ""}`}><input type="checkbox" checked={spec.consumers.includes(k)} onChange={() => setSpec("consumers", spec.consumers.includes(k) ? spec.consumers.filter((x) => x !== k) : [...spec.consumers, k])} /><c.icon size={13} aria-hidden /> {c.label}</label>)}</div></div>
            <div className="field" style={{ gridColumn: "1 / -1" }}><label htmlFor="d-tags">Tags</label><input id="d-tags" className="input" value={spec.tags.join(", ")} onChange={(e) => setSpec("tags", e.target.value.split(",").map((x) => x.trim()).filter(Boolean))} /></div>
          </div>)}
        {tab === "semantics" && (
          <div className="grid two">
            <div className="card stack"><h3>Datasets</h3><div className="chips">{model.data?.nodes.map((n) => <label key={n.id} className={`chip${spec.datasets.includes(n.id) ? " on" : ""}`}><input type="checkbox" checked={spec.datasets.includes(n.id)} onChange={() => setSpec("datasets", spec.datasets.includes(n.id) ? spec.datasets.filter((x) => x !== n.id) : [...spec.datasets, n.id])} />{n.label} <span className="faint">· {n.kind}</span></label>)}</div>
              <Link className="btn sm ghost" to={`/explorer?model=${p!.model_id}`}>See the relationships in the explorer</Link></div>
            <div className="card stack"><h3>Metrics and KPIs</h3><div className="chips">{allMetrics.map((m) => <label key={m} className={`chip${spec.metrics.includes(m) ? " on" : ""}`}><input type="checkbox" checked={spec.metrics.includes(m)} onChange={() => setSpec("metrics", spec.metrics.includes(m) ? spec.metrics.filter((x) => x !== m) : [...spec.metrics, m])} />{m}</label>)}</div>
              <span className="faint" style={{ fontSize: 12 }}>Only approved metrics from the published model can be chosen; consumers cannot redefine them.</span></div>
          </div>)}
        {tab === "quality" && (
          <div className="grid two">
            <div className="card stack"><h3>Data quality expectations</h3>
              {spec.quality.map((r, i) => (
                <div key={i} className="row wrap" style={{ gap: 6 }}>
                  <select className="input" style={{ width: 160 }} aria-label="Dataset" value={r.dataset} onChange={(e) => setSpec("quality", spec.quality.map((x, j) => j === i ? { ...x, dataset: e.target.value } : x))}>{spec.datasets.map((d) => <option key={d}>{d}</option>)}</select>
                  <select className="input" style={{ width: 150 }} aria-label="Field" value={r.field} onChange={(e) => setSpec("quality", spec.quality.map((x, j) => j === i ? { ...x, field: e.target.value } : x))}><option value="">(whole dataset)</option>{fields(r.dataset).map((f) => <option key={f}>{f}</option>)}</select>
                  <select className="input" style={{ width: 150 }} aria-label="Rule" value={r.rule} onChange={(e) => setSpec("quality", spec.quality.map((x, j) => j === i ? { ...x, rule: e.target.value } : x))}><option value="not_null">not null</option><option value="unique">unique</option><option value="row_count_min">min. row count</option><option value="valid_values">valid values</option></select>
                  {(r.rule === "row_count_min" || r.rule === "valid_values") && <input className="input" style={{ width: 160 }} aria-label="Rule value" value={r.value ?? ""} onChange={(e) => setSpec("quality", spec.quality.map((x, j) => j === i ? { ...x, value: e.target.value } : x))} />}
                  <button type="button" className="btn sm ghost" aria-label="Remove rule" onClick={() => setSpec("quality", spec.quality.filter((_, j) => j !== i))}><Trash2 size={14} /></button>
                </div>))}
              <button type="button" className="btn sm" onClick={() => setSpec("quality", [...spec.quality, { dataset: spec.datasets[0] ?? "", field: "", rule: "not_null" }])}><Plus size={14} /> Add expectation</button>
              <span className="faint" style={{ fontSize: 12 }}>Written into the contract as ODCS library checks (nullValues, duplicateValues, rowCount, invalidValues).</span></div>
            <div className="card stack"><h3>Business rules</h3>
              {spec.business_rules.map((b, i) => <div key={i} className="row"><input className="input" aria-label={`Rule ${i + 1}`} value={b} onChange={(e) => setSpec("business_rules", spec.business_rules.map((x, j) => j === i ? e.target.value : x))} /><button type="button" className="btn sm ghost" aria-label="Remove" onClick={() => setSpec("business_rules", spec.business_rules.filter((_, j) => j !== i))}><Trash2 size={14} /></button></div>)}
              <button type="button" className="btn sm" onClick={() => setSpec("business_rules", [...spec.business_rules, ""])}><Plus size={14} /> Add rule</button></div>
          </div>)}
        {tab === "sla" && (
          <div className="grid two">
            <div className="card stack"><h3>Freshness and retention</h3>
              <div className="row"><label htmlFor="f-v">Refreshed at least every</label><input id="f-v" className="input" style={{ width: 90 }} type="number" min={1} value={spec.freshness.value ?? ""} onChange={(e) => setSpec("freshness", { ...spec.freshness, value: e.target.value })} />
                <select className="input" style={{ width: 110 }} aria-label="Unit" value={spec.freshness.unit} onChange={(e) => setSpec("freshness", { ...spec.freshness, unit: e.target.value })}><option value="m">minutes</option><option value="h">hours</option><option value="d">days</option></select></div>
              <div className="row"><label htmlFor="f-r">Retention (days)</label><input id="f-r" className="input" style={{ width: 110 }} type="number" min={1} value={spec.retention_days ?? ""} onChange={(e) => setSpec("retention_days", e.target.value)} /></div></div>
            <div className="card stack"><h3>Access requirements</h3>
              <p className="faint" style={{ fontSize: 12 }}>The roles a consumer needs. Enforcement stays with Ranger: queries run as the person asking.</p>
              {spec.access.map((a, i) => <div key={i} className="row wrap" style={{ gap: 6 }}>
                <input className="input" style={{ width: 180 }} placeholder="Ranger role" aria-label="Role" value={a.role} onChange={(e) => setSpec("access", spec.access.map((x, j) => j === i ? { ...x, role: e.target.value } : x))} />
                <input className="input spacer" placeholder="What it grants" aria-label="Description" value={a.description} onChange={(e) => setSpec("access", spec.access.map((x, j) => j === i ? { ...x, description: e.target.value } : x))} />
                <button type="button" className="btn sm ghost" aria-label="Remove" onClick={() => setSpec("access", spec.access.filter((_, j) => j !== i))}><Trash2 size={14} /></button></div>)}
              <button type="button" className="btn sm" onClick={() => setSpec("access", [...spec.access, { role: "", access: "read", description: "" }])}><Plus size={14} /> Add role</button></div>
          </div>)}
        {tab === "materialization" && (
          <div className="card stack"><h3>Optional materialization</h3>
            <p className="muted" style={{ fontSize: 13 }}>By default a product is purely semantic: nothing is copied. A curated Iceberg view can be proposed for heavy, repeated queries; Semantic Forge generates the SQL from the model, and your platform team applies it through its change process.</p>
            <div className="row wrap"><label className="check"><input type="radio" name="m" checked={spec.materialization.mode !== "view"} onChange={() => setSpec("materialization", { mode: "none" })} /> None (recommended)</label>
              <label className="check"><input type="radio" name="m" checked={spec.materialization.mode === "view"} onChange={() => setSpec("materialization", { ...spec.materialization, mode: "view" })} /> Curated view</label></div>
            {spec.materialization.mode === "view" && <div className="form-grid"><div className="field"><label htmlFor="m-n">View name</label><input id="m-n" className="input" value={spec.materialization.name ?? ""} onChange={(e) => setSpec("materialization", { ...spec.materialization, name: e.target.value })} /></div>
              <div className="field"><label htmlFor="m-d">Group by (model.dataset.field, comma-separated)</label><input id="m-d" className="input" value={(spec.materialization.dimensions ?? []).join(", ")} onChange={(e) => setSpec("materialization", { ...spec.materialization, dimensions: e.target.value.split(",").map((x) => x.trim()).filter(Boolean) })} /></div></div>}
            {mat.data?.sql && <CodeView text={mat.data.sql} lang="yaml" maxHeight={300} />}
            {mat.data?.error && <div className="notice fail">{mat.data.error}</div>}
          </div>)}
      </fieldset>
      {tab === "contract" && (
        <div className="card stack">
          <div className="row"><h3>Open Data Contract (ODCS v3.1.0)</h3><div className="spacer" />{p!.contract?.valid ? <StatusBadge status="ok">valid against the ODCS schema</StatusBadge> : <StatusBadge status="failed">invalid</StatusBadge>}</div>
          {p!.contract?.errors.length ? <ul className="events">{p!.contract.errors.map((e) => <li key={e} style={{ color: "var(--fail)" }}>{e}</li>)}</ul> : null}
          <CodeView text={p!.contract?.yaml ?? ""} />
        </div>)}
      {tab === "versions" && (
        <div className="grid two">
          <div className="card stack"><h3>Published versions</h3>
            {!p!.versions?.length ? <Empty title="Not published yet" /> : <table className="data compact"><thead><tr><th>Version</th><th>Status</th><th>Model revision</th><th>By</th><th /></tr></thead><tbody>
              {p!.versions.map((v, i) => <tr key={v.version}><td>v{v.version}</td><td>{v.status}</td><td className="mono">{v.model_revision?.slice(0, 10)}</td><td>{v.created_by} · {timeAgo(v.created_at)}</td>
                <td className="row" style={{ gap: 4 }}><a className="btn sm ghost" href={`/api/products/${id}/contract?version=${v.version}`} aria-label={`Download v${v.version}`}><Download size={13} /></a>
                  {i < p!.versions!.length - 1 && <button className="btn sm ghost" onClick={() => setCmp({ a: p!.versions![i + 1].version, b: v.version })}><GitCompare size={13} /></button>}</td></tr>)}
            </tbody></table>}
            {cmp && (cmpQ.isLoading ? <Loading /> : cmpQ.data && <div className="stack tight"><b>v{cmp.a} → v{cmp.b}</b>
              {Object.keys(cmpQ.data.spec_changes).length > 0 && <div className="facts">{Object.keys(cmpQ.data.spec_changes).map((k) => <span key={k} className="badge warn">{k} changed</span>)}</div>}
              <pre className="code diff-text">{cmpQ.data.contract_diff.split("\n").map((l, i) => <span key={i} className={l.startsWith("+") ? "add-t" : l.startsWith("-") ? "del-t" : ""}>{l}{"\n"}</span>)}</pre></div>)}
          </div>
          <div className="card stack"><h3>Lifecycle history</h3>
            <ul className="events">{p!.events?.map((e, i) => <li key={i}><b>{e.from || "∅"} → {e.to}</b> by {e.actor} · {timeAgo(e.at)}{e.note ? ` — ${e.note}` : ""}</li>)}</ul></div>
        </div>)}
    </div>
  );
}

async function fetchJson<T>(method: string, url: string, body: unknown): Promise<T> {
  const r = await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) {
    let msg = r.statusText;
    try { const d = await r.json(); msg = typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail); } catch { /* not JSON */ }
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}
