import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, GitBranch, Network, Sparkles, Upload } from "lucide-react";
import { api, type ModelSummary, type OntoClass, type OntoProposal, type OntoVersion, type OntoView } from "../lib/api";
import { KIND_COLOR, MappingFlow, OntologyOrbit } from "../components/OntologyOrbit";
import { CodeView } from "../components/CodeView";
import { Empty, Kpi, Loading, PageHead, timeAgo, useToast } from "../components/ui";

const VStatus = ({ s }: { s: string }) => <span className={`badge ${s === "published" ? "ok" : s === "draft" ? "info" : ""}`}>{s}</span>;

type Tab = "map" | "taxonomy" | "mappings" | "versions" | "assistant" | "graph";
const KIND_LABEL: Record<string, string> = { entity: "Entity", event: "Event", asset: "Information asset", concept: "Concept", relationship: "Relationship", other: "Core" };

function ClassPanel({ view, name }: { view: OntoView; name: string | null }) {
  const c = view.classes.find((x) => x.name === name);
  if (!c) return <div className="card faint" style={{ fontSize: 13 }}>Select a class to see its attributes, links and mapping.</div>;
  const m = view.mappings.find((x) => x.class === c.name);
  const inbound = view.links.filter((l) => l.to === c.name);
  const subs = view.classes.filter((x) => x.parent === c.name);
  return (
    <div className="card stack tight class-panel" key={c.name}>
      <div className="row" style={{ gap: 8 }}><span className="kind-dot" style={{ background: KIND_COLOR[c.kind] }} /><b style={{ fontSize: 16 }}>{c.name}</b>
        <span className="badge">{KIND_LABEL[c.kind]}</span><span className="badge">{c.layer}</span>{c.abstract && <span className="badge">abstract</span>}</div>
      {c.description && <p className="muted" style={{ fontSize: 13 }}>{c.description}</p>}
      <div className="faint" style={{ fontSize: 12 }}>is a {c.parent ?? "—"}{subs.length ? ` · ${subs.length} subclass(es): ${subs.map((s) => s.name).join(", ")}` : ""}</div>
      {c.attributes.length > 0 && <table className="data compact"><thead><tr><th>Attribute</th><th>Range</th></tr></thead>
        <tbody>{c.attributes.map((a) => <tr key={a.name}><td className="mono">{a.name}{a.identifier ? " 🔑" : ""}</td><td className="mono faint">{a.range}</td></tr>)}</tbody></table>}
      {inbound.length > 0 && <div style={{ fontSize: 12.5 }}>Referenced by {inbound.map((l) => <span key={l.from + l.via} className="badge mono" style={{ marginRight: 4 }}>{l.from}.{l.via}</span>)}</div>}
      {m ? <div className="notice ok" style={{ fontSize: 12.5 }}>Mapped to <b className="mono">{m.dataset}</b> ({m.table}) · key <span className="mono">{m.primary.join(", ")}</span>
        {m.alias_templates.length > 0 && <> · alias <span className="mono">{m.alias_templates.join(", ")}</span></>}</div>
        : !c.abstract && c.kind !== "relationship" && <div className="notice warn" style={{ fontSize: 12.5 }}>Not mapped to any dataset yet.</div>}
    </div>
  );
}

function Tree({ view, onSelect, selected }: { view: OntoView; onSelect: (c: string) => void; selected: string | null }) {
  const kids = useMemo(() => { const m = new Map<string, OntoClass[]>(); for (const c of view.classes) if (c.parent) m.set(c.parent, [...(m.get(c.parent) ?? []), c]); return m; }, [view]);
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const roots = view.classes.filter((c) => !c.parent || !view.classes.some((x) => x.name === c.parent));
  const node = (c: OntoClass, d: number): React.ReactNode => {
    const k = kids.get(c.name) ?? [];
    const open = !closed.has(c.name);
    return (
      <li key={c.name}>
        <div className={`tree-row ${selected === c.name ? "sel" : ""}`} style={{ paddingLeft: d * 18 }}>
          {k.length ? <button className="icon-btn" aria-label={open ? "Collapse" : "Expand"} onClick={() => setClosed((s) => { const n = new Set(s); if (open) n.add(c.name); else n.delete(c.name); return n; })}>
            {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}</button> : <span style={{ width: 22 }} />}
          <span className="kind-dot" style={{ background: KIND_COLOR[c.kind] }} />
          <button className="link-btn" onClick={() => onSelect(c.name)}>{c.name}</button>
          {c.mapped_to && <span className="badge ok mono" style={{ fontSize: 10.5 }}>{c.mapped_to}</span>}
          {k.length > 0 && <span className="faint" style={{ fontSize: 11 }}>{k.length}</span>}
        </div>
        {open && k.length > 0 && <ul className="tree">{k.map((x) => node(x, d + 1))}</ul>}
      </li>);
  };
  return <ul className="tree card">{roots.map((r) => node(r, 0))}</ul>;
}

function Versions({ versions, current, onOpen }: { versions: OntoVersion[]; current: OntoVersion; onOpen: (id: string) => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const same = versions.filter((v) => v.ontology === current.ontology);
  const [cmp, setCmp] = useState<string>(same.find((v) => v.id !== current.id)?.id ?? "");
  const diff = useQuery({ queryKey: ["onto-diff", cmp, current.id], enabled: !!cmp, queryFn: () => api.get<{ schema: string; mapping: string; classes_added: string[]; classes_removed: string[] }>(`/api/ontology/diff?a=${cmp}&b=${current.id}`) });
  const publish = useMutation({ mutationFn: () => api.post<OntoVersion>(`/api/ontology/versions/${current.id}/publish`),
    onSuccess: () => { toast("Ontology version published"); qc.invalidateQueries({ queryKey: ["onto"] }); } });
  const [show, setShow] = useState<"schema" | "mapping">("schema");
  return (
    <div className="stack">
      <div className="card stack tight">
        <div className="row wrap" style={{ gap: 8 }}><b>{current.ontology} {current.version}</b><VStatus s={current.status} /><span className="badge">{current.source}</span>
          <span className="faint mono" style={{ fontSize: 11 }}>sha256 {current.sha256.slice(0, 12)} · graph {current.content_hash?.slice(0, 12)}</span><span className="spacer" />
          {current.status === "draft" && <button className="btn primary sm" disabled={publish.isPending || (current.problems?.length ?? 0) > 0} onClick={() => publish.mutate()}>Publish</button>}</div>
        {publish.error && <div className="notice fail" style={{ fontSize: 13 }}>{(publish.error as Error).message}</div>}
        {current.problems && current.problems.length > 0 && <div className="notice warn" style={{ fontSize: 12.5 }}><b>Helios validation</b><ul>{current.problems.map((p) => <li key={p}>{p}</li>)}</ul></div>}
        <div className="faint" style={{ fontSize: 12 }}>by {current.created_by} {timeAgo(current.created_at)}{current.published_by ? ` · published by ${current.published_by}` : ""}{current.notes ? ` · ${current.notes}` : ""}</div>
      </div>
      <div className="table-wrap"><table className="data"><thead><tr><th>Version</th><th>Status</th><th>Source</th><th>Author</th><th>Created</th><th /></tr></thead>
        <tbody>{same.map((v) => <tr key={v.id} className={v.id === current.id ? "sel" : ""}><td className="mono">{v.version}</td><td><VStatus s={v.status} /></td><td>{v.source}</td>
          <td>{v.created_by}</td><td className="faint">{timeAgo(v.created_at)}</td><td><button className="btn sm ghost" onClick={() => onOpen(v.id)}>Open</button></td></tr>)}</tbody></table></div>
      {same.length > 1 && <div className="card stack tight">
        <div className="row" style={{ gap: 8 }}><b>Compare</b><select className="input" style={{ width: 220 }} value={cmp} onChange={(e) => setCmp(e.target.value)} aria-label="Compare with version">
          {same.filter((v) => v.id !== current.id).map((v) => <option key={v.id} value={v.id}>{v.version} ({v.status})</option>)}</select>
          {diff.data && <span className="faint" style={{ fontSize: 12 }}>+{diff.data.classes_added.length} / −{diff.data.classes_removed.length} classes</span>}</div>
        {diff.data && <CodeView text={(diff.data.schema || "(schema unchanged)") + "\n" + (diff.data.mapping || "(mapping unchanged)")} maxHeight={360} />}
      </div>}
      <div className="seg" role="tablist">{(["schema", "mapping"] as const).map((k) => <button key={k} role="tab" aria-selected={show === k} className={show === k ? "on" : ""} onClick={() => setShow(k)}>{k === "schema" ? "LinkML schema" : "Helios source mapping"}</button>)}</div>
      <CodeView text={(show === "schema" ? current.schema_yaml : current.mapping_yaml) ?? "(no mapping)"} lang="yaml" maxHeight={420} />
    </div>
  );
}

function Importer({ onCreated }: { onCreated: (id: string) => void }) {
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelSummary[]>("/api/models") });
  const [schema, setSchema] = useState(""), [mapping, setMapping] = useState(""), [model, setModel] = useState("");
  const check = useMutation({ mutationFn: () => api.post<{ ok: boolean; problems: string[]; view?: OntoView }>("/api/ontology/validate", { schema_yaml: schema, mapping_yaml: mapping || null, model_id: model || null }) });
  const save = useMutation({ mutationFn: () => api.post<OntoVersion>("/api/ontology/versions", { schema_yaml: schema, mapping_yaml: mapping || null, model_id: model || null, notes: "imported" }),
    onSuccess: (v) => onCreated(v.id) });
  const file = (set: (s: string) => void) => (e: React.ChangeEvent<HTMLInputElement>) => { const f = e.target.files?.[0]; if (f) f.text().then(set); };
  return (
    <form className="card stack tight" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <b><Upload size={15} /> Import a LinkML extension</b>
      <span className="faint" style={{ fontSize: 12 }}>Import only <span className="mono">linkml:types</span> and <span className="mono">sf_core</span>; other imports are refused so parsing never reaches the network or the file system.</span>
      <div className="row wrap" style={{ gap: 12 }}>
        <label className="field"><span>Schema (.yaml)</span><input type="file" accept=".yaml,.yml" onChange={file(setSchema)} /></label>
        <label className="field"><span>Source mapping (optional)</span><input type="file" accept=".yaml,.yml" onChange={file(setMapping)} /></label>
        <label className="field"><span>Semantic model</span><select className="input" value={model} onChange={(e) => setModel(e.target.value)}><option value="">none</option>
          {models.data?.filter((m) => m.status === "published").map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
      </div>
      <textarea className="input mono" rows={6} aria-label="Schema YAML" placeholder="…or paste the LinkML schema here" value={schema} onChange={(e) => setSchema(e.target.value)} spellCheck={false} />
      <div className="row" style={{ gap: 8 }}><button type="button" className="btn" disabled={!schema} onClick={() => check.mutate()}>Validate with Helios</button>
        <button className="btn primary" disabled={!schema || save.isPending}>Save as draft</button>
        {check.data && <span className={check.data.ok ? "ok-text" : "fail-text"} style={{ fontSize: 13 }}>{check.data.ok ? `Valid: ${check.data.view?.stats.classes} classes` : `${check.data.problems.length} problem(s)`}</span>}</div>
      {check.data && !check.data.ok && <ul className="notice warn" style={{ fontSize: 12.5 }}>{check.data.problems.map((p) => <li key={p}>{p}</li>)}</ul>}
      {save.error && <div className="notice fail" style={{ fontSize: 13 }}>{(save.error as Error).message}</div>}
    </form>
  );
}

function Assistant({ onCreated }: { onCreated: (id: string) => void }) {
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelSummary[]>("/api/models") });
  const [model, setModel] = useState("");
  const [picked, setPicked] = useState<Record<string, OntoProposal>>({});
  const prop = useMutation({ mutationFn: () => api.post<{ proposals: OntoProposal[]; llm: boolean; base: string | null }>(`/api/ontology/propose/${model}`),
    onSuccess: (r) => setPicked(Object.fromEntries(r.proposals.filter((p) => p.confidence >= 0.6).map((p) => [p.id, p]))) });
  const apply = useMutation({ mutationFn: () => api.post<OntoVersion>(`/api/ontology/apply/${model}`, { accepted: Object.values(picked) }), onSuccess: (v) => onCreated(v.id) });
  const edit = (id: string, patch: Partial<OntoProposal>) => setPicked((p) => ({ ...p, [id]: { ...p[id], ...patch } }));
  return (
    <div className="stack">
      <div className="card row wrap" style={{ gap: 10 }}>
        <Sparkles size={18} style={{ color: "var(--accent-text)" }} aria-hidden />
        <span>Propose classes for the datasets and joins a published model does not map yet.</span><span className="spacer" />
        <select className="input" style={{ width: 220 }} value={model} onChange={(e) => setModel(e.target.value)} aria-label="Semantic model"><option value="">Choose a model…</option>
          {models.data?.filter((m) => m.status === "published").map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}</select>
        <button className="btn primary" disabled={!model || prop.isPending} onClick={() => prop.mutate()}>{prop.isPending ? "Thinking…" : "Propose"}</button>
      </div>
      {prop.data && (prop.data.proposals.length === 0 ? <Empty title="Everything is mapped" icon={<GitBranch size={22} />}>Every dataset and join in this model already has a class.</Empty> : <>
        <div className="faint" style={{ fontSize: 12.5 }}>{prop.data.llm ? "Structure-based proposals refined by the configured LLM. Names and parents are validated." : "Structure-based proposals. Configure an LLM to get better names and descriptions."} Accepted proposals become a new <b>draft</b> that a reviewer publishes.</div>
        <div className="proposal-grid">{prop.data.proposals.map((p, i) => {
          const on = !!picked[p.id];
          const cur = picked[p.id] ?? p;
          return (
            <div key={p.id} className={`card proposal ${on ? "on" : ""}`} style={{ animationDelay: `${i * 50}ms`, borderTopColor: KIND_COLOR[p.kind] }}>
              <label className="row" style={{ gap: 8 }}><input type="checkbox" checked={on} onChange={() => setPicked((x) => { const n = { ...x }; if (on) delete n[p.id]; else n[p.id] = p; return n; })} />
                <input className="input mono" style={{ fontWeight: 600 }} value={cur.class} disabled={!on} onChange={(e) => edit(p.id, { class: e.target.value })} aria-label={`Class name for ${p.id}`} /></label>
              <div className="row wrap" style={{ gap: 4 }}><span className="badge">{cur.parent}</span><span className="badge mono">{p.dataset ?? p.relationship}</span><span className="faint" style={{ fontSize: 11 }}>{Math.round(p.confidence * 100)}% · {p.source}</span></div>
              {p.description && <div className="muted" style={{ fontSize: 12.5 }}>{p.description}</div>}
              <div className="faint" style={{ fontSize: 12 }}>{p.rationale}{p.primary?.length ? ` · key ${p.primary.join(", ")}` : ""}</div>
            </div>);
        })}</div>
        <div className="row"><button className="btn primary" disabled={!Object.keys(picked).length || apply.isPending} onClick={() => apply.mutate()}>Create draft with {Object.keys(picked).length} class(es)</button>
          {apply.error && <span className="fail-text" style={{ fontSize: 13 }}>{(apply.error as Error).message}</span>}</div>
      </>)}
      {prop.error && <div className="notice fail">{(prop.error as Error).message}</div>}
    </div>
  );
}

export default function Ontology() {
  const versions = useQuery({ queryKey: ["onto", "list"], queryFn: () => api.get<OntoVersion[]>("/api/ontology/versions") });
  const [vid, setVid] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("map");
  const [sel, setSel] = useState<string | null>("Equipment");
  useEffect(() => {
    if (!vid && versions.data?.length) setVid((versions.data.find((v) => v.status === "published") ?? versions.data[0]).id);
  }, [versions.data, vid]);
  const cur = useQuery({ queryKey: ["onto", "v", vid], enabled: !!vid, queryFn: () => api.get<OntoVersion>(`/api/ontology/versions/${vid}`) });
  const qc = useQueryClient();
  const opened = (id: string) => { qc.invalidateQueries({ queryKey: ["onto"] }); setVid(id); setTab("versions"); };
  const tabs: [Tab, string][] = [["map", "Ontology map"], ["taxonomy", "Taxonomy"], ["mappings", "Mappings"], ["versions", "Versions"], ["assistant", "AI assistant"], ["graph", "Knowledge graph"]];
  const v = cur.data?.view;
  return (
    <div className="page wide">
      <PageHead eyebrow="Ontology studio" title="Business meaning, versioned">
        Each domain extension is LinkML on top of the Semantic Forge core and is parsed by Helios's own ontology parser. A Helios source
        mapping links its classes to semantic-model datasets, so documents, answers and agents share one vocabulary.
      </PageHead>
      {versions.isLoading ? <Loading /> : !versions.data?.length ? (
        <div className="stack"><Empty title="No ontology yet" icon={<Network size={22} />}>Install the Refinery demo pack, import a LinkML extension, or let the assistant propose one from a published model.</Empty>
          <Importer onCreated={opened} /><Assistant onCreated={opened} /></div>) : (
        <>
          <div className="row wrap" style={{ gap: 10 }}>
            <select className="input" style={{ width: 300 }} value={vid ?? ""} onChange={(e) => setVid(e.target.value)} aria-label="Ontology version">
              {versions.data.map((x) => <option key={x.id} value={x.id}>{x.ontology} {x.version} — {x.status}</option>)}</select>
            {v && <div className="grid kpis" style={{ flex: 1 }}><Kpi label="Classes" value={v.stats.classes} /><Kpi label="Attributes" value={v.stats.attributes} /><Kpi label="Mapped to datasets" value={v.stats.mapped} /><Kpi label="Graph nodes · edges" value={`${v.stats.nodes} · ${v.stats.edges}`} /></div>}
          </div>
          <div className="seg big" role="tablist" aria-label="Ontology views">{tabs.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}</div>
          {!cur.data ? <Loading /> : !v ? <div className="notice fail">{cur.data.problems?.join("; ")}</div> : <>
            {tab === "map" && <div className="onto-grid"><div className="card"><OntologyOrbit view={v} selected={sel} onSelect={setSel} />
              <div className="row wrap legend" style={{ gap: 12 }}>{Object.entries(KIND_LABEL).map(([k, l]) => <span key={k} className="row" style={{ gap: 4, fontSize: 12 }}><span className="kind-dot" style={{ background: KIND_COLOR[k] }} />{l}</span>)}
                <span className="faint" style={{ fontSize: 12 }}>halo = mapped to data · dashed = attribute range</span></div></div><ClassPanel view={v} name={sel} /></div>}
            {tab === "taxonomy" && <div className="onto-grid"><Tree view={v} onSelect={setSel} selected={sel} /><ClassPanel view={v} name={sel} /></div>}
            {tab === "mappings" && <div className="stack"><div className="card"><MappingFlow view={v} onSelect={(c) => { setSel(c); setTab("map"); }} /></div>
              <div className="two-col"><div className="card stack tight"><b>Relationships</b>{v.relationships.map((r) => <div key={r.relationship} className="mono" style={{ fontSize: 12.5 }}>{r.relationship} → <b>{r.edge}</b></div>)}</div>
                <div className="card stack tight"><b>Glossary concepts</b>{v.concepts.map((c) => <div key={c.term} style={{ fontSize: 13 }}>{c.term} → <b>{c.class}</b> <span className="faint mono">{c.element}</span></div>)}</div></div></div>}
            {tab === "versions" && <div className="stack"><Versions versions={versions.data} current={cur.data} onOpen={setVid} /><Importer onCreated={opened} /></div>}
          </>}
          {tab === "assistant" && <Assistant onCreated={opened} />}
          {tab === "graph" && <div className="card stack roadmap-card">
            <b><Network size={16} /> Instance knowledge graph: roadmap</b>
            <p className="muted">Helios's design includes an operational knowledge graph: instances of these classes (each pump, order and reading) crawled from the warehouse
              through the source mapping and served by a graph gateway. <b>Helios 0.3.0 does not include it</b>, and Semantic Forge does not run a graph database, so nothing here pretends to.</p>
            <p className="muted">What is ready today: the parsed ontology graph and its content hash ({cur.data?.content_hash?.slice(0, 16)}…), the validated source mapping, and identifier
              resolution, which document intelligence uses to link documents to warehouse records as the signed-in user.</p>
          </div>}
        </>)}
    </div>
  );
}
