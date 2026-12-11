import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Database, Rocket } from "lucide-react";
import { api, type Overview as OverviewData, type SetupStatus } from "../lib/api";
import { Empty, ErrorState, Kpi, Loading, PageHead, StatusBadge, timeAgo } from "../components/ui";

const LAYERS = [
  { id: "physical", tag: "Physical data", color: "var(--layer-physical)",
    text: "Iceberg tables in the lakehouse, queried through Impala. Ranger decides what each person may read. Nothing is copied." },
  { id: "semantic", tag: "Semantic model", color: "var(--layer-semantic)",
    text: "Helios proposes datasets, fields, verified joins and metrics; people review them; the result is published as Apache Ossie." },
  { id: "ontology", tag: "Business ontology", color: "var(--layer-ontology)",
    text: "Business concepts, synonyms and hierarchies mapped onto the semantic model (Ontology studio, planned for phase 6)." },
  { id: "product", tag: "Data products", color: "var(--layer-product)",
    text: "Owned, versioned products with contracts and service levels over approved semantics (Product factory, phase 3)." },
  { id: "agent", tag: "AI agents", color: "var(--layer-agent)",
    text: "Agents discover approved semantics through MCP; Helios compiles the SQL; the query runs as the person asking." },
];

export default function Overview() {
  const q = useQuery({ queryKey: ["overview"], queryFn: () => api.get<OverviewData>("/api/overview"), refetchInterval: 15000 });
  const setup = useQuery({ queryKey: ["setup"], queryFn: () => api.get<SetupStatus>("/api/setup/status") });
  const [layer, setLayer] = useState("semantic");

  if (q.isLoading) return <div className="page"><Loading lines={6} /></div>;
  if (q.error) return <div className="page"><ErrorState error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data!;
  if (!d.available) return <div className="page"><ErrorState error={new Error(d.error ?? d.helios_error ?? "Helios is unavailable")} retry={() => q.refetch()} /></div>;
  const t = d.totals;
  const published = d.models.filter((m) => m.status === "published");
  const counts: Record<string, string> = {
    physical: `${d.data_sources.length}`, semantic: `${t.published_models}`, ontology: "—", product: "—", agent: `${d.query_stats.total}`,
  };
  const countLabel: Record<string, string> = {
    physical: "data sources", semantic: "published models", ontology: "phase 6", product: "phase 3", agent: "governed queries",
  };
  const active = LAYERS.find((l) => l.id === layer)!;

  return (
    <div className="page">
      <PageHead eyebrow="Executive overview" title="Your semantic estate"
        actions={<Link className="btn" to="/sources"><Database size={16} /> Data sources</Link>}>
        Every figure on this page is computed from the live Helios registry, the published Ossie models and this
        application's audit trail.
      </PageHead>

      {setup.data?.needs_setup && (
        <div className="notice info" role="note">
          <Rocket size={18} aria-hidden />
          <div className="spacer">
            <b>Finish setting up Semantic Forge.</b> Connect Impala and your inference endpoint, or load a demo pack to explore with synthetic data.
          </div>
          <Link className="btn primary sm" to="/setup">Open setup <ArrowRight size={14} /></Link>
        </div>
      )}

      <section className="grid kpis" aria-label="Key figures">
        <Kpi label="Data sources" value={d.data_sources.length} sub={`${d.data_sources.filter((s) => s.demo).length} demo`} />
        <Kpi label="Published models" value={t.published_models} sub={`${t.revisions} ${t.revisions === 1 ? "revision" : "revisions"}`} />
        <Kpi label="Datasets" value={t.datasets} sub={`${t.facts} fact · ${t.datasets - t.facts} dimension`} />
        <Kpi label="Approved metrics" value={t.metrics} sub="defined once, compiled by Helios" />
        <Kpi label="Approved joins" value={t.relationships} sub="verified relationships" />
        <Kpi label="Semantic coverage" value={d.semantic_coverage == null ? "—" : `${Math.round(d.semantic_coverage * 100)}%`}
          meter={d.semantic_coverage} sub={`${t.described_fields} of ${t.fields} fields described`} />
        <Kpi label="Governed queries" value={d.query_stats.total} sub={`${d.query_stats.denied} denied · ${d.query_stats.errors} failed`} />
      </section>

      <section className="card" aria-labelledby="arch-title">
        <div className="card-head">
          <h2 id="arch-title">From physical data to business knowledge</h2>
          <div className="spacer" />
          <span className="faint" style={{ fontSize: 12 }}>Select a layer</span>
        </div>
        <div className="flow">
          {LAYERS.map((l) => (
            <button key={l.id} className="flow-node" aria-pressed={layer === l.id} onClick={() => setLayer(l.id)}
              style={{ ["--layer" as string]: l.color }}>
              <span className="tag">{l.tag}</span>
              <span className="big">{counts[l.id]}</span>
              <span className="faint" style={{ fontSize: 12 }}>{countLabel[l.id]}</span>
            </button>
          ))}
        </div>
        <p className="muted" style={{ marginTop: 16 }} aria-live="polite">{active.text}</p>
      </section>

      <div className="grid two">
        <section className="card flush" aria-labelledby="models-title">
          <div className="card-head" style={{ padding: "18px 20px 0" }}><h2 id="models-title">Published models</h2></div>
          {published.length === 0 ? (
            <Empty title="No published models yet">Run discovery on your warehouse, or load a demo pack from Data sources.</Empty>
          ) : (
            <div className="table-wrap"><table className="data">
              <thead><tr><th>Model</th><th>Datasets</th><th>Metrics</th><th>Joins</th><th>Coverage</th><th>Latest revision</th></tr></thead>
              <tbody>{published.map((m) => (
                <tr key={m.id}>
                  <td><b>{m.name}</b><div className="faint mono" style={{ fontSize: 12 }}>{m.id}</div></td>
                  <td>{m.counts?.datasets ?? "—"}</td><td>{m.counts?.metrics ?? "—"}</td><td>{m.counts?.relationships ?? "—"}</td>
                  <td>{m.counts ? `${Math.round((m.counts.described_fields / Math.max(1, m.counts.fields)) * 100)}%` : "—"}</td>
                  <td><span className="mono" style={{ fontSize: 12 }}>{m.latest_revision?.id.slice(0, 10)}</span><div className="faint" style={{ fontSize: 12 }}>{timeAgo(m.latest_revision?.published_at)}</div></td>
                </tr>))}
              </tbody></table></div>
          )}
        </section>

        <section className="card flush" aria-labelledby="exc-title">
          <div className="card-head" style={{ padding: "18px 20px 0" }}><h2 id="exc-title">Governance exceptions</h2></div>
          {d.exceptions.length === 0 ? <Empty title="No exceptions">Denied requests and failures appear here.</Empty> : (
            <div className="table-wrap"><table className="data"><tbody>
              {d.exceptions.map((e) => (
                <tr key={e.id}><td><StatusBadge status={e.outcome === "denied" ? "warning" : "failed"}>{e.outcome}</StatusBadge></td>
                  <td><span className="mono" style={{ fontSize: 12 }}>{e.action}</span><div className="faint" style={{ fontSize: 12 }}>{e.actor} · {e.target ?? ""}</div></td>
                  <td className="faint" style={{ whiteSpace: "nowrap" }}>{timeAgo(e.at)}</td></tr>))}
            </tbody></table></div>
          )}
        </section>
      </div>

      <section className="card flush" aria-labelledby="act-title">
        <div className="card-head" style={{ padding: "18px 20px 0" }}><h2 id="act-title">Recent activity</h2></div>
        {d.activity.length === 0 ? <Empty title="Nothing yet" /> : (
          <div className="table-wrap"><table className="data">
            <thead><tr><th>When</th><th>Who</th><th>What</th><th>Target</th><th>Outcome</th></tr></thead>
            <tbody>{d.activity.map((e) => (
              <tr key={e.id}><td className="faint" style={{ whiteSpace: "nowrap" }}>{timeAgo(e.at)}</td><td>{e.actor}</td>
                <td className="mono" style={{ fontSize: 12 }}>{e.action}</td><td>{e.target ?? "—"}</td>
                <td><StatusBadge status={e.outcome === "ok" ? "ok" : e.outcome === "denied" ? "warning" : "failed"}>{e.outcome}</StatusBadge></td></tr>))}
            </tbody></table></div>
        )}
      </section>
    </div>
  );
}
