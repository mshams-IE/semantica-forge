import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Background, Controls, Handle, MarkerType, MiniMap, Position, ReactFlow, ReactFlowProvider,
  type Edge, type Node, type NodeProps, useReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import dagre from "@dagrejs/dagre";
import { KeyRound, Orbit, Search, Sparkles, Workflow } from "lucide-react";
import { FlowEdge, type FlowEdgeData } from "../components/FlowEdge";
import { api, type DiscoveryRun, type Graph, type GraphEdge, type GraphNode, type ModelSummary } from "../lib/api";
import { Empty, ErrorState, Loading, PageHead, StatusBadge } from "../components/ui";

const KIND_COLOR: Record<string, string> = { fact: "var(--layer-product)", dimension: "var(--layer-semantic)", bridge: "var(--layer-ontology)", lookup: "var(--layer-physical)", other: "var(--layer-physical)" };

type TableData = { node: GraphNode; dim: boolean; hit: boolean; vertical: boolean };

function TableNode({ data, selected }: NodeProps<Node<TableData>>) {
  const n = data.node;
  const keys = n.columns.filter((c) => c.key);
  return (
    <div className={`tnode${selected ? " sel" : ""}${data.dim ? " dim" : ""}${data.hit ? " hit" : ""}`} style={{ ["--kind" as string]: KIND_COLOR[n.kind] ?? KIND_COLOR.other }}>
      <Handle type="target" position={data.vertical ? Position.Top : Position.Left} />
      <div className="tnode-kind">{n.kind}{n.decision && n.decision !== "pending" ? ` · ${n.decision}` : ""}</div>
      <div className="tnode-name">{n.label}</div>
      <div className="tnode-meta mono">{n.table}{n.rows != null ? ` · ${n.rows.toLocaleString()} rows` : ""}</div>
      {keys.length > 0 && <div className="tnode-keys">{keys.slice(0, 3).map((k) => <span key={k.name}><KeyRound size={10} aria-hidden /> {k.name}</span>)}</div>}
      <Handle type="source" position={data.vertical ? Position.Bottom : Position.Right} />
    </div>
  );
}
const nodeTypes = { table: TableNode };
const edgeTypes = { flow: FlowEdge };

function layout(g: Graph): Record<string, { x: number; y: number }> {
  const d = new dagre.graphlib.Graph();
  d.setGraph({ rankdir: "TB", nodesep: 60, ranksep: 90 });
  d.setDefaultEdgeLabel(() => ({}));
  g.nodes.forEach((n) => d.setNode(n.id, { width: 230, height: 96 }));
  g.edges.forEach((e) => d.setEdge(e.source, e.target));
  dagre.layout(d);
  return Object.fromEntries(g.nodes.map((n) => { const p = d.node(n.id); return [n.id, { x: p.x - 115, y: p.y - 48 }]; }));
}

/** Radial layout: the most connected dataset at the centre, the rest in rings by distance. */
function constellation(g: Graph): Record<string, { x: number; y: number }> {
  const deg: Record<string, number> = {};
  g.edges.forEach((e) => { deg[e.source] = (deg[e.source] ?? 0) + 1; deg[e.target] = (deg[e.target] ?? 0) + 1; });
  const hub = [...g.nodes].sort((a, b) => (deg[b.id] ?? 0) - (deg[a.id] ?? 0))[0]?.id;
  const dist: Record<string, number> = { [hub]: 0 };
  const queue = [hub];
  while (queue.length) {
    const cur = queue.shift()!;
    g.edges.forEach((e) => {
      const nb = e.source === cur ? e.target : e.target === cur ? e.source : null;
      if (nb && dist[nb] === undefined) { dist[nb] = dist[cur] + 1; queue.push(nb); }
    });
  }
  const maxd = Math.max(0, ...Object.values(dist));
  g.nodes.forEach((n) => { if (dist[n.id] === undefined) dist[n.id] = maxd + 1; });
  const rings: Record<number, string[]> = {};
  g.nodes.forEach((n) => { (rings[dist[n.id]] ??= []).push(n.id); });
  const out: Record<string, { x: number; y: number }> = {};
  Object.entries(rings).forEach(([r, ids]) => {
    const radius = Number(r) * 300;
    ids.forEach((id, i) => {
      const a = (i / ids.length) * Math.PI * 2 + Number(r) * 0.6;
      out[id] = { x: Math.cos(a) * radius * 1.25 - 115, y: Math.sin(a) * radius * 0.8 - 48 };
    });
  });
  return out;
}

function edgeStyle(e: GraphEdge): Partial<Edge> {
  const rejected = e.decision === "reject" || e.origin === "LLM rejected";
  const weak = e.status === "suggested" || e.origin === "LLM confirmed";
  const color = rejected ? "var(--fail)" : e.origin === "key scout" ? "var(--accent)" : "var(--layer-semantic)";
  return {
    style: { stroke: color, strokeWidth: 1 + 2.5 * (e.match_ratio ?? e.confidence ?? 0.5), strokeDasharray: weak || rejected ? "6 5" : undefined },
    markerEnd: { type: MarkerType.ArrowClosed, color },
    labelStyle: { fill: "var(--text-muted)", fontSize: 11, fontFamily: "var(--font-mono)" },
    labelBgStyle: { fill: "var(--surface)" },
  };
}

function Canvas({ graph, onPickTables, onMakeProduct }: { graph: Graph; onPickTables: (ids: string[]) => void; onMakeProduct?: (ids: string[]) => void }) {
  const [query, setQuery] = useState("");
  const [minConf, setMinConf] = useState(0);
  const [showWeak, setShowWeak] = useState(true);
  const [focus, setFocus] = useState<{ kind: "node" | "edge"; id: string } | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [mode, setMode] = useState<"flow" | "constellation">("flow");
  const [animate, setAnimate] = useState(false);            // motion is opt-in here; the Overview keeps the living flow
  const [hover, setHover] = useState<string | null>(null);
  const rf = useReactFlow();
  const reduce = useMemo(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches, []);
  const pos = useMemo(() => (mode === "flow" ? layout(graph) : constellation(graph)), [graph, mode]);
  useEffect(() => { const t = setTimeout(() => rf.fitView({ padding: 0.14, maxZoom: 1.1, duration: 500 }), 30); return () => clearTimeout(t); }, [mode, rf, graph]);
  const q = query.trim().toLowerCase();
  const visibleEdges = graph.edges.filter((e) => (showWeak || (e.status !== "suggested" && e.origin !== "LLM rejected")) && ((e.match_ratio ?? e.confidence ?? 1) >= minConf));
  const neighbours = useMemo(() => {
    if (!focus || focus.kind !== "node") return null;
    const s = new Set([focus.id]);
    visibleEdges.forEach((e) => { if (e.source === focus.id) s.add(e.target); if (e.target === focus.id) s.add(e.source); });
    return s;
  }, [focus, visibleEdges]);
  const nodes: Node<TableData>[] = graph.nodes.map((n) => ({
    id: n.id, type: "table", position: pos[n.id], selected: selected.includes(n.id),
    data: { node: n, vertical: mode === "flow", dim: neighbours ? !neighbours.has(n.id) : false,
            hit: !!q && (n.label.toLowerCase().includes(q) || n.table.toLowerCase().includes(q) || n.columns.some((c) => c.name.toLowerCase().includes(q))) },
  }));
  const edges: Edge<FlowEdgeData>[] = visibleEdges.map((e) => {
    const st = edgeStyle(e);
    const color = String((st.style as { stroke: string }).stroke);
    const ratio = e.match_ratio ?? e.confidence ?? 0.5;
    const focused = (focus?.kind === "edge" && focus.id === e.id) || (focus?.kind === "node" && (e.source === focus.id || e.target === focus.id));
    const dim = !!neighbours && !(neighbours.has(e.source) && neighbours.has(e.target));
    return {
      id: e.id, source: e.source, target: e.target, type: "flow", markerEnd: st.markerEnd,
      data: { color, weight: Number((st.style as { strokeWidth: number }).strokeWidth), dashed: !!(st.style as { strokeDasharray?: string }).strokeDasharray,
              particles: !animate || e.decision === "reject" || e.origin === "LLM rejected" ? 0 : Math.max(1, Math.round(ratio * 4)),
              orphans: animate ? e.unmatched ?? 0 : 0, label: e.label, pill: e.match_ratio != null ? `${Math.round(e.match_ratio * 100)}%` : e.cardinality.replace(/_/g, " "),
              focused, hover: hover === e.id, dim, reduce },
    };
  });
  const fNode = focus?.kind === "node" ? graph.nodes.find((n) => n.id === focus.id) : null;
  const fEdge = focus?.kind === "edge" ? graph.edges.find((e) => e.id === focus.id) : null;
  const onSel = useCallback(({ nodes: ns }: { nodes: Node[] }) => setSelected(ns.map((n) => n.id)), []);
  useEffect(() => { if (q) { const hit = nodes.find((n) => n.data.hit); if (hit) rf.setCenter(hit.position.x + 115, hit.position.y + 48, { zoom: 1.1, duration: 400 }); } }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="explorer">
      <div className="explorer-tools row wrap">
        <label className="search"><Search size={15} aria-hidden /><input aria-label="Search tables and columns" placeholder="Search tables and columns" value={query} onChange={(e) => setQuery(e.target.value)} /></label>
        <label className="row" style={{ gap: 8, fontSize: 13 }}>Min. evidence <input type="range" min={0} max={1} step={0.05} value={minConf} onChange={(e) => setMinConf(Number(e.target.value))} aria-label="Minimum overlap or confidence" /> <span className="mono">{Math.round(minConf * 100)}%</span></label>
        <label className="check" style={{ fontSize: 13 }}><input type="checkbox" checked={showWeak} onChange={(e) => setShowWeak(e.target.checked)} /> Show suggested and rejected</label>
        <label className="check" style={{ fontSize: 13 }}><input type="checkbox" checked={animate} onChange={(e) => setAnimate(e.target.checked)} /> Animate data flow</label>
        <div className="seg" role="group" aria-label="Layout">
          <button className={mode === "flow" ? "on" : ""} aria-pressed={mode === "flow"} onClick={() => setMode("flow")}><Workflow size={14} /> Flow</button>
          <button className={mode === "constellation" ? "on" : ""} aria-pressed={mode === "constellation"} onClick={() => setMode("constellation")}><Orbit size={14} /> Constellation</button>
        </div>
        <div className="spacer" />
        <div className="legend"><span><i style={{ background: "var(--layer-product)" }} />fact</span><span><i style={{ background: "var(--layer-semantic)" }} />dimension</span><span><i className="line" style={{ background: "var(--layer-semantic)" }} />verified join</span><span><i className="line" style={{ background: "var(--accent)" }} />key scout</span><span><i className="line dashed" />suggested</span></div>
      </div>
      <div className="explorer-body">
        <div className="flow-wrap" aria-label="Relationship graph. Use Tab to reach the detail panel.">
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} fitView fitViewOptions={{ padding: 0.14, maxZoom: 1.1 }} minZoom={0.2} proOptions={{ hideAttribution: true }}
            onNodeClick={(_, n) => setFocus({ kind: "node", id: n.id })} onEdgeClick={(_, e) => setFocus({ kind: "edge", id: e.id })}
            onEdgeMouseEnter={(_, e) => setHover(e.id)} onEdgeMouseLeave={() => setHover(null)}
            onPaneClick={() => setFocus(null)} onSelectionChange={onSel} selectionOnDrag panOnDrag={[1, 2]} multiSelectionKeyCode="Shift">
            <Background gap={24} color="var(--border)" />
            {graph.nodes.length > 10 && <MiniMap position="bottom-right" style={{ width: 150, height: 100 }} pannable zoomable nodeColor={(n) => KIND_COLOR[(n.data as TableData).node.kind] ?? "#888"} maskColor="rgba(10,19,34,.6)" />}
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
        <aside className="card explorer-panel" aria-live="polite">
          {selected.length > 1 && (
            <div className="stack tight" style={{ marginBottom: 16 }}>
              <b>{selected.length} tables selected</b>
              {onMakeProduct && <button className="btn primary sm" onClick={() => onMakeProduct(selected)}><Sparkles size={14} /> Create a data product from these</button>}
              <button className={`btn sm${onMakeProduct ? "" : " primary"}`} onClick={() => onPickTables(selected)}><Sparkles size={14} /> Discover these as a model</button>
              <span className="faint" style={{ fontSize: 12 }}>Drag on the canvas to lasso; Shift-click to add.</span>
            </div>)}
          {fNode ? (
            <div className="stack tight">
              <span className="badge" style={{ color: KIND_COLOR[fNode.kind] }}>{fNode.kind}</span>
              <h3>{fNode.label}</h3>
              <div className="faint mono" style={{ fontSize: 12 }}>{fNode.table.includes(".") || !fNode.database ? fNode.table : `${fNode.database}.${fNode.table}`}</div>
              {fNode.description && <p className="muted" style={{ fontSize: 13 }}>{fNode.description}</p>}
              {fNode.rows != null && <div style={{ fontSize: 13 }}><b>{fNode.rows.toLocaleString()}</b> rows</div>}
              {fNode.metrics && fNode.metrics.length > 0 && <div className="row wrap" style={{ gap: 6 }}>{fNode.metrics.map((m) => <span key={m} className="badge accent mono">{m}</span>)}</div>}
              <table className="data compact"><tbody>{fNode.columns.map((c) => <tr key={c.name}><td className="mono">{c.key && <KeyRound size={11} aria-label="key" />} {c.name}</td><td className="faint mono">{c.type}</td></tr>)}</tbody></table>
            </div>
          ) : fEdge ? (
            <div className="stack tight">
              <span className="badge">{fEdge.origin}</span>
              <h3 className="mono" style={{ fontSize: 14 }}>{fEdge.source.split(".").pop()} → {fEdge.target.split(".").pop()}</h3>
              <div className="mono" style={{ fontSize: 12 }}>{fEdge.label}</div>
              <dl className="kv">
                <dt>Cardinality</dt><dd>{fEdge.cardinality.replace(/_/g, " ")}</dd>
                {fEdge.match_ratio != null && <><dt>Values found in target</dt><dd>{(fEdge.match_ratio * 100).toFixed(1)}%</dd></>}
                {fEdge.distinct_values != null && <><dt>Distinct values</dt><dd>{fEdge.distinct_values}</dd></>}
                {fEdge.unmatched != null && <><dt>Orphan values</dt><dd>{fEdge.unmatched}</dd></>}
                {fEdge.confidence != null && <><dt>Confidence</dt><dd>{Math.round(fEdge.confidence * 100)}%</dd></>}
                <dt>Status</dt><dd>{fEdge.status}{fEdge.decision ? ` · ${fEdge.decision}` : ""}</dd>
              </dl>
              {(fEdge.unmatched ?? 0) > 0 && <p className="faint" style={{ fontSize: 12 }}>Orphan values exist on the referring side: an inner join drops those rows.</p>}
            </div>
          ) : <p className="muted" style={{ fontSize: 13 }}>Select a table or a join to see its evidence. Relationships come from metadata and profiling; no operational rows are shown or copied.</p>}
        </aside>
      </div>
    </div>
  );
}

export default function Explorer() {
  const [params, setParams] = useSearchParams();
  const nav = useNavigate();
  const run = params.get("run");
  const model = params.get("model");
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api.get<DiscoveryRun[]>("/api/discovery/runs"), retry: false });
  const models = useQuery({ queryKey: ["models"], queryFn: () => api.get<ModelSummary[]>("/api/models") });
  const qs = run ? `run=${run}` : model ? `model=${model}` : "";
  const graph = useQuery({ queryKey: ["graph", qs], enabled: !!qs, queryFn: () => api.get<Graph>(`/api/explorer/graph?${qs}`) });
  useEffect(() => {
    if (!qs && models.data) {
      const first = models.data.find((m) => m.status === "published");
      if (first) setParams({ model: first.id }, { replace: true });
    }
  }, [qs, models.data, setParams]);
  const value = run ? `run:${run}` : model ? `model:${model}` : "";
  return (
    <div className="page wide">
      <PageHead eyebrow="Relationship explorer" title="How your data connects"
        actions={
          <select className="input" style={{ minWidth: 320 }} aria-label="Graph source" value={value}
            onChange={(e) => { const [k, id] = e.target.value.split(":"); setParams({ [k]: id }); }}>
            <option value="" disabled>Choose a model or discovery run</option>
            <optgroup label="Published models">{models.data?.filter((m) => m.status === "published").map((m) => <option key={m.id} value={`model:${m.id}`}>{m.name}</option>)}</optgroup>
            {runs.data && <optgroup label="Discovery runs">{runs.data.map((r) => <option key={r.id} value={`run:${r.id}`}>{r.model_id} · {r.id} · {r.status}</option>)}</optgroup>}
          </select>}>
        Datasets and verified joins: width shows how many values match, dashed lines are suggestions awaiting judgement,
        orange lines are joins found by the key scout beyond Helios's naming rules.
      </PageHead>
      {!qs ? <Empty title="Nothing to show yet">Publish a model or start a discovery run.</Empty>
        : graph.isLoading ? <Loading lines={5} /> : graph.error ? <ErrorState error={graph.error} /> :
          graph.data!.nodes.length === 0 ? <Empty title="This run has no harvested tables yet" /> : (
            <>
              <div className="row wrap" style={{ gap: 8 }}>
                <StatusBadge status="ok">{graph.data!.nodes.length} datasets</StatusBadge>
                <StatusBadge status="ok">{graph.data!.edges.length} relationships</StatusBadge>
                {run && <Link className="btn sm" to={`/review?run=${run}`}>Open in review</Link>}
              </div>
              <ReactFlowProvider><Canvas graph={graph.data!} onMakeProduct={model ? (ids) => nav(`/products?new=1&model=${model}&datasets=${encodeURIComponent(ids.join(","))}`) : undefined} onPickTables={(ids) => nav(`/discovery?tables=${encodeURIComponent(ids.map((i) => (i.includes(".") ? i : `${graph.data!.nodes.find((n) => n.id === i)?.table ?? i}`)).join(","))}`)} /></ReactFlowProvider>
            </>)}
    </div>
  );
}
