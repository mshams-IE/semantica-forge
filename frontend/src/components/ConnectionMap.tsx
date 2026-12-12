import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Bot, BrainCircuit, Database, Library, PlugZap } from "lucide-react";
import { api, type CheckResult, type Me } from "../lib/api";
import { ChecksList, ErrorState, Loading, StatusBadge, timeAgo } from "./ui";

interface TopoNode {
  id: string; kind: string; label: string; configured: boolean; host: string | null; status: string; role: string;
  test: string | null; last_test: { status: string; at: string; by: string } | null; identity?: string | null; demo?: boolean; model?: string | null; models?: number;
}
interface Topology { hub: { label: string; helios: string; mode: string }; nodes: TopoNode[]; activity: { queries: number; denied: number }; }

const ICON: Record<string, typeof Database> = { engine: Database, catalog: BookOpen, llm: BrainCircuit, registry: Library, agents: Bot };
const STATUS_COLOR: Record<string, string> = { ok: "var(--ok)", warning: "var(--warn)", failed: "var(--fail)", untested: "var(--warn)", off: "var(--text-faint)", planned: "var(--text-faint)", live_only: "var(--text-faint)" };
const STATUS_LABEL: Record<string, string> = { ok: "healthy", warning: "warning", failed: "failing", untested: "not tested", off: "not configured", planned: "planned", live_only: "live only" };

const W = 900, H = 430, CX = W / 2, CY = H / 2;

/** Hub-and-spoke map of everything Semantic Forge connects to. Healthy links carry flowing
 *  data; untested ones pulse amber; failing ones are red and still; unconfigured ones are faint. */
export function ConnectionMap() {
  const qc = useQueryClient();
  const topo = useQuery({ queryKey: ["topology"], queryFn: () => api.get<Topology>("/api/connections"), refetchInterval: 20000 });
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/me") });
  const [sel, setSel] = useState<string | null>(null);
  const [result, setResult] = useState<Record<string, CheckResult>>({});
  const test = useMutation({
    mutationFn: (n: TopoNode) => api.post<CheckResult>(`/api/admin/config/test/${n.test}`),
    onSuccess: (r, n) => { setResult((x) => ({ ...x, [n.id]: r })); qc.invalidateQueries({ queryKey: ["topology"] }); },
  });
  const reduce = useMemo(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches, []);
  if (topo.isLoading) return <Loading lines={4} />;
  if (topo.error) return <ErrorState error={topo.error} />;
  const t = topo.data!;
  const n = t.nodes.length;
  const pos = t.nodes.map((_, i) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / n;
    return { x: CX + Math.cos(a) * 330, y: CY + Math.sin(a) * 160 };
  });
  const node = t.nodes.find((x) => x.id === sel);
  const isAdmin = me.data?.roles.includes("admin");
  return (
    <div className="conn-map">
      <svg viewBox={`0 0 ${W} ${H}`} className="conn-svg" role="group" aria-label="Connection map">
        <defs>
          <filter id="cglow" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="4" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
          <radialGradient id="hub-g"><stop offset="0" stopColor="var(--brand-orange)" stopOpacity=".35" /><stop offset="1" stopColor="var(--brand-orange)" stopOpacity="0" /></radialGradient>
        </defs>
        <ellipse cx={CX} cy={CY} rx={330} ry={160} fill="none" stroke="var(--border)" strokeDasharray="2 8" />
        {t.nodes.map((nd, i) => {
          const p = pos[i];
          const color = STATUS_COLOR[nd.status] ?? "var(--text-faint)";
          const live = nd.status === "ok";
          const d = `M${CX} ${CY} L${p.x} ${p.y}`;
          return (
            <g key={nd.id}>
              <path id={`cl-${i}`} d={d} stroke={color} strokeWidth={live ? 2 : 1.4} opacity={nd.configured || nd.demo ? .8 : .3}
                strokeDasharray={live ? undefined : "5 6"} className={nd.status === "untested" ? "pulse-line" : undefined} />
              {live && !reduce && [0, 1, 2].map((k) => (
                <circle key={k} r={k === 0 ? 3.4 : 2.3} fill={k === 0 ? "var(--brand-orange)" : "var(--brand-ember)"} filter="url(#cglow)">
                  <animateMotion dur="2.4s" begin={`${k * 0.8}s`} repeatCount="indefinite" keyPoints={k % 2 ? "1;0" : "0;1"} keyTimes="0;1" calcMode="linear"><mpath href={`#cl-${i}`} /></animateMotion>
                </circle>))}
            </g>
          );
        })}
        <circle cx={CX} cy={CY} r={92} fill="url(#hub-g)" className={reduce ? undefined : "hub-breathe"} />
        <g transform={`translate(${CX - 74}, ${CY - 40})`}>
          <rect width="148" height="80" rx="16" className="hub-card" />
          <text x="74" y="34" textAnchor="middle" className="hub-title">SEMANTIC <tspan fill="var(--accent-text)">FORGE</tspan></text>
          <text x="74" y="54" textAnchor="middle" className="hub-sub">Helios {t.hub.helios} embedded</text>
          <text x="74" y="69" textAnchor="middle" className="hub-sub">{t.activity.queries} governed queries</text>
        </g>
        {t.nodes.map((nd, i) => {
          const p = pos[i];
          const Icon = ICON[nd.kind] ?? Database;
          const color = STATUS_COLOR[nd.status] ?? "var(--text-faint)";
          const on = sel === nd.id;
          return (
            <g key={nd.id} transform={`translate(${p.x - 86}, ${p.y - 34})`} className={`conn-node${on ? " on" : ""}`} role="button" tabIndex={0}
              aria-pressed={on} aria-label={`${nd.label}: ${STATUS_LABEL[nd.status] ?? nd.status}`}
              onClick={() => setSel(on ? null : nd.id)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSel(on ? null : nd.id); } }}>
              {nd.status === "ok" && !reduce && <rect x="-4" y="-4" width="180" height="76" rx="16" fill="none" stroke={color} className="node-ping" />}
              <rect width="172" height="68" rx="13" className="conn-card" style={{ stroke: on ? "var(--brand-orange-bright)" : undefined }} />
              <foreignObject x="12" y="12" width="26" height="26"><Icon size={22} color={nd.configured || nd.demo ? "var(--text)" : "var(--text-faint)"} aria-hidden /></foreignObject>
              <text x="44" y="27" className="conn-label">{nd.label}</text>
              <text x="44" y="44" className="conn-host">{(nd.host ?? (nd.configured ? "configured" : "—")).slice(0, 22)}</text>
              <circle cx="156" cy="18" r="5" fill={color} />
              <text x="16" y="60" className="conn-status" fill={color}>{STATUS_LABEL[nd.status] ?? nd.status}</text>
            </g>
          );
        })}
      </svg>
      <aside className="conn-panel card" aria-live="polite">
        {!node ? (
          <div className="stack tight">
            <b>Live connection map</b>
            <p className="muted" style={{ fontSize: 13 }}>Orange flow on a link means its last check passed. Amber dashes have not been tested; red links are failing. Select a system for details{isAdmin ? " and a live test" : ""}.</p>
            <div className="row wrap" style={{ gap: 6 }}>{Object.entries(STATUS_LABEL).map(([k, v]) => <span key={k} className="badge"><span className="dot" style={{ color: STATUS_COLOR[k] }} />{v}</span>)}</div>
          </div>
        ) : (
          <div className="stack tight">
            <div className="row"><h3>{node.label}</h3><div className="spacer" /><StatusBadge status={node.status === "ok" ? "ok" : node.status === "failed" ? "failed" : node.status === "off" || node.status === "planned" || node.status === "live_only" ? "skipped" : "warning"}>{STATUS_LABEL[node.status]}</StatusBadge></div>
            <p className="muted" style={{ fontSize: 13 }}>{node.role}</p>
            <dl className="kv">
              {node.host && <><dt>Endpoint</dt><dd className="mono">{node.host}</dd></>}
              {node.identity && <><dt>Caller identity</dt><dd>{node.identity}</dd></>}
              {node.model && <><dt>Model</dt><dd className="mono">{node.model}</dd></>}
              {node.last_test && <><dt>Last test</dt><dd>{node.last_test.status} · {timeAgo(node.last_test.at)} by {node.last_test.by}</dd></>}
            </dl>
            {node.test && isAdmin && (node.configured ? (
              <button className="btn primary sm" disabled={test.isPending} onClick={() => test.mutate(node)}><PlugZap size={14} /> {test.isPending ? "Testing…" : "Test now"}</button>
            ) : <Link className="btn sm" to="/admin">Configure in Admin and settings</Link>)}
            {result[node.id] && <ChecksList checks={result[node.id].checks} />}
          </div>
        )}
      </aside>
    </div>
  );
}
