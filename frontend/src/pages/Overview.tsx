import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Database, Rocket } from "lucide-react";
import { api, type Overview as OverviewData, type SetupStatus } from "../lib/api";
import { Empty, ErrorState, Kpi, Loading, PageHead, StatusBadge, timeAgo } from "../components/ui";
import { LivingArchitecture } from "../components/LivingArchitecture";

export default function Overview() {
  const q = useQuery({ queryKey: ["overview"], queryFn: () => api.get<OverviewData>("/api/overview"), refetchInterval: 15000 });
  const setup = useQuery({ queryKey: ["setup"], queryFn: () => api.get<SetupStatus>("/api/setup/status") });

  if (q.isLoading) return <div className="page"><Loading lines={6} /></div>;
  if (q.error) return <div className="page"><ErrorState error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data!;
  if (!d.available) return <div className="page"><ErrorState error={new Error(d.error ?? d.helios_error ?? "Helios is unavailable")} retry={() => q.refetch()} /></div>;
  const t = d.totals;
  const published = d.models.filter((m) => m.status === "published");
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
            <b>Finish setting up Semantic Forge.</b> Connect Impala and your inference endpoint, or open the Demo workspace to explore with synthetic data.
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
        <Kpi label="Data products" value={d.products.published} sub={`${d.products.active} active · ${d.products.in_review} in review`} />
        <Kpi label="Governed queries" value={d.query_stats.total} sub={`${d.query_stats.denied} denied · ${d.query_stats.errors} failed`} />
      </section>

      <section className="card" aria-labelledby="arch-title">
        <div className="card-head">
          <h2 id="arch-title">From physical data to business knowledge</h2>
          <div className="spacer" />
          <span className="faint" style={{ fontSize: 12 }}>Live: flow follows real activity · select a stage</span>
        </div>
        <LivingArchitecture stats={{ sources: d.data_sources.length, demoSources: d.data_sources.filter((x) => x.demo).length, datasets: t.datasets,
          joins: t.relationships, metrics: t.metrics, models: t.published_models, coverage: d.semantic_coverage, queries: d.query_stats.total,
          denied: d.query_stats.denied, products: d.products.published, agents: null }} />
      </section>

      <div className="grid two">
        <section className="card flush" aria-labelledby="models-title">
          <div className="card-head" style={{ padding: "18px 20px 0" }}><h2 id="models-title">Published models</h2></div>
          {published.length === 0 ? (
            <Empty title="No published models yet">Run discovery on your warehouse, or explore the curated models in the Demo workspace.</Empty>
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
