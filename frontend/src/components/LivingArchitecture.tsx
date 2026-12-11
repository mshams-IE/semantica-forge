import { useMemo, useState } from "react";

export interface ArchStats {
  sources: number; demoSources: number; datasets: number; joins: number; metrics: number; models: number;
  coverage: number | null; queries: number; denied: number; products: number | null; agents: number | null;
}

interface Stage { id: string; x: number; title: string; sub: string; color: string; lines: (s: ArchStats) => string[]; detail: string; }

const STAGES: Stage[] = [
  { id: "lakehouse", x: 130, title: "Cloudera Lakehouse", sub: "Iceberg · Impala · Atlas · Ranger", color: "var(--layer-physical)",
    lines: (s) => [`${s.sources} data source${s.sources === 1 ? "" : "s"}`, s.demoSources ? `${s.demoSources} demo` : "enterprise"],
    detail: "Data stays in Iceberg tables. Impala runs every query; Ranger decides what each person may read; Atlas supplies glossary and lineage." },
  { id: "helios", x: 390, title: "Helios semantic engine", sub: "harvest · profile · propose · compile", color: "var(--layer-semantic)",
    lines: (s) => [`${s.datasets} datasets`, `${s.joins} verified joins`],
    detail: "Embedded as a library: discovers semantics from evidence, and compiles every governed query deterministically from approved definitions." },
  { id: "models", x: 650, title: "Apache Ossie models", sub: "reviewed · versioned · portable", color: "var(--layer-ontology)",
    lines: (s) => [`${s.models} published`, s.coverage == null ? "—" : `${Math.round(s.coverage * 100)}% described`],
    detail: "What people approved in the review studio, published as Ossie revisions: business names, metrics, joins and synonyms." },
  { id: "products", x: 910, title: "Data products", sub: "owned · contracted · discoverable", color: "var(--layer-product)",
    lines: (s) => [`${s.products ?? 0} published product${s.products === 1 ? "" : "s"}`, `${s.metrics} approved metrics`],
    detail: "Owned, versioned products with ODCS contracts over approved semantics. No data is copied to publish one." },
  { id: "agents", x: 1170, title: "AI agents and apps", sub: "MCP · Agent Studio · BI", color: "var(--layer-agent)",
    lines: (s) => [`${s.queries} governed queries`, s.denied ? `${s.denied} denied` : "0 denied"],
    detail: "Agents find approved semantics and ask for metrics; Helios compiles the SQL; the warehouse runs it as the person asking." },
];

const Y = 96;
const CW = 200, HW = CW / 2;

/** The end-to-end architecture as a living flow: particles travel from the lakehouse to the
 *  agents; their number follows real activity (sources, models, governed queries). */
export function LivingArchitecture({ stats }: { stats: ArchStats }) {
  const [active, setActive] = useState("helios");
  const reduce = useMemo(() => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches, []);
  const flows = [
    { from: 0, to: 1, n: Math.min(6, 1 + stats.sources) },
    { from: 1, to: 2, n: Math.min(6, 1 + Math.ceil(stats.joins / 3)) },
    { from: 2, to: 3, n: Math.min(6, 1 + stats.models) },
    { from: 3, to: 4, n: Math.min(8, 1 + Math.ceil(Math.log2(1 + stats.queries))) },
  ];
  const stage = STAGES.find((s) => s.id === active)!;
  return (
    <div className="arch">
      <svg viewBox="0 0 1300 196" role="group" aria-label="Architecture: from the Cloudera lakehouse to AI agents" className="arch-svg">
        <defs>
          <filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3.5" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
          <linearGradient id="flow-grad" x1="0" x2="1"><stop offset="0" stopColor="var(--layer-physical)" /><stop offset=".5" stopColor="var(--layer-semantic)" /><stop offset="1" stopColor="var(--brand-orange)" /></linearGradient>
        </defs>
        {flows.map((f, i) => {
          const a = STAGES[f.from].x + HW, b = STAGES[f.to].x - HW;
          const d = `M${a} ${Y} C ${a + 40} ${Y - 46}, ${b - 40} ${Y + 46}, ${b} ${Y}`;
          return (
            <g key={i}>
              <path id={`arch-p${i}`} d={d} fill="none" stroke="var(--border-strong)" strokeWidth="2" />
              <path d={d} fill="none" stroke="url(#flow-grad)" strokeWidth="2" className="arch-dash" />
              {!reduce && Array.from({ length: f.n }).map((_, k) => (
                <circle key={k} r={k % 3 === 0 ? 3.6 : 2.4} fill={k % 3 === 0 ? "var(--brand-orange)" : "var(--brand-ember)"} filter="url(#glow)">
                  <animateMotion dur={`${2.6 + (k % 3) * .4}s`} begin={`${(k * 2.6) / f.n}s`} repeatCount="indefinite" rotate="auto">
                    <mpath href={`#arch-p${i}`} />
                  </animateMotion>
                </circle>
              ))}
            </g>
          );
        })}
        {STAGES.map((s) => {
          const on = s.id === active;
          const [l1, l2] = s.lines(stats);
          return (
            <g key={s.id} className={`arch-node${on ? " on" : ""}`} transform={`translate(${s.x - HW}, ${Y - 74})`} tabIndex={0} role="button"
              aria-pressed={on} aria-label={`${s.title}: ${l1}, ${l2}`} onClick={() => setActive(s.id)}
              onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setActive(s.id); } }}
              style={{ ["--layer" as string]: s.color }}>
              <rect width={CW} height="148" rx="14" className="arch-card" />
              <rect width={CW} height="4" rx="2" fill={s.color} />
              {on && <rect width={CW} height="148" rx="14" fill="none" stroke={s.color} strokeWidth="2" filter="url(#glow)" />}
              <text x="16" y="30" className="arch-title">{s.title}</text>
              <text x="16" y="48" className="arch-sub">{s.sub}</text>
              <text x="16" y="94" className="arch-big">{l1}</text>
              <text x="16" y="120" className="arch-small">{l2}</text>
            </g>
          );
        })}
      </svg>
      <p className="arch-detail" aria-live="polite"><b style={{ color: stage.color }}>{stage.title}.</b> {stage.detail}</p>
    </div>
  );
}
