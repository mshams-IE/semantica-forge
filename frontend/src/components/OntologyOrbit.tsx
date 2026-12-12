import { useMemo, useState } from "react";
import type { OntoClass, OntoView } from "../lib/api";

export const KIND_COLOR: Record<string, string> = {
  entity: "#F96702", event: "#5B9BFF", asset: "#2BB39A", concept: "#A47CF3", relationship: "#E8A317", other: "#8A99AD",
};

/** Radial ontology map: the core ontology at the centre, each kind branch on its own sector,
 *  subclasses further out. IS_A edges are solid curves; attribute ranges are animated dashed arcs. */
export function OntologyOrbit({ view, selected, onSelect }: { view: OntoView; selected: string | null; onSelect: (c: string) => void }) {
  const [hover, setHover] = useState<string | null>(null);
  const W = 900, H = 800, cx = W / 2, cy = H / 2;
  const layout = useMemo(() => {
    const byName = new Map(view.classes.map((c) => [c.name, c]));
    const children = new Map<string, OntoClass[]>();
    for (const c of view.classes) if (c.parent) children.set(c.parent, [...(children.get(c.parent) ?? []), c]);
    const depth = (c: OntoClass): number => (c.parent && byName.has(c.parent) ? 1 + depth(byName.get(c.parent)!) : 0);
    const pos = new Map<string, { x: number; y: number; r: number; depth: number }>();
    const roots = view.classes.filter((c) => !c.parent || !byName.has(c.parent));
    // leaves count per subtree, for proportional sectors
    const leaves = (c: OntoClass): number => { const k = children.get(c.name) ?? []; return k.length ? k.reduce((s, x) => s + leaves(x), 0) : 1; };
    const place = (c: OntoClass, a0: number, a1: number) => {
      const d = depth(c);
      const rad = [0, 120, 235, 335, 385][Math.min(d, 4)];
      const a = (a0 + a1) / 2;
      pos.set(c.name, { x: cx + rad * Math.cos(a), y: cy + rad * Math.sin(a), r: d === 0 ? 30 : d === 1 ? 20 : 14, depth: d });
      const kids = (children.get(c.name) ?? []).sort((x, y) => x.kind.localeCompare(y.kind) || x.name.localeCompare(y.name));
      const total = kids.reduce((s, k) => s + leaves(k), 0);
      let cur = a0;
      for (const k of kids) { const span = ((a1 - a0) * leaves(k)) / total; place(k, cur, cur + span); cur += span; }
    };
    let cur = -Math.PI / 2;
    const total = roots.reduce((s, r) => s + leaves(r), 0);
    for (const r of roots) { const span = (2 * Math.PI * leaves(r)) / total; place(r, cur, cur + span); cur += span; }
    return pos;
  }, [view, cx, cy]);
  const focus = hover ?? selected;
  // a ring whose labels would collide shows them only for the focused neighbourhood
  const crowded = useMemo(() => {
    const per = new Map<number, number>();
    layout.forEach((p) => per.set(p.depth, (per.get(p.depth) ?? 0) + 1));
    const rad = [0, 120, 235, 335, 385];
    return new Set([...per].filter(([d, n]) => d > 0 && n * 115 > 2 * Math.PI * rad[Math.min(d, 4)]).map(([d]) => d));
  }, [layout]);
  const related = useMemo(() => {
    if (!focus) return null;
    const s = new Set([focus]);
    for (const c of view.classes) if (c.name === focus && c.parent) s.add(c.parent); else if (c.parent === focus) s.add(c.name);
    for (const l of view.links) if (l.from === focus) s.add(l.to); else if (l.to === focus) s.add(l.from);
    return s;
  }, [focus, view]);
  const dim = (n: string) => (related && !related.has(n) ? 0.18 : 1);
  const curve = (a: { x: number; y: number }, b: { x: number; y: number }, bend = 0.18) => {
    const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2, dx = b.x - a.x, dy = b.y - a.y;
    return `M${a.x},${a.y} Q${mx - dy * bend},${my + dx * bend} ${b.x},${b.y}`;
  };
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="onto-orbit" role="img" aria-label={`Ontology map with ${view.classes.length} classes`}>
      <defs>
        <radialGradient id="orbit-core"><stop offset="0" stopColor="#F96702" stopOpacity=".35" /><stop offset="1" stopColor="#F96702" stopOpacity="0" /></radialGradient>
        <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="var(--text-faint)" /></marker>
      </defs>
      {[120, 235, 335].map((r) => <circle key={r} cx={cx} cy={cy} r={r} className="orbit-ring" />)}
      <circle cx={cx} cy={cy} r={170} fill="url(#orbit-core)" className="breathe" />
      {view.classes.filter((c) => c.parent && layout.has(c.parent)).map((c) => {
        const a = layout.get(c.parent!)!, b = layout.get(c.name)!;
        return <path key={`isa-${c.name}`} d={curve(a, b, 0.08)} className="isa-edge" style={{ opacity: dim(c.name) * (related ? 1 : 0.7), stroke: KIND_COLOR[c.kind] }} />;
      })}
      {view.links.map((l, i) => {
        const a = layout.get(l.from), b = layout.get(l.to);
        if (!a || !b) return null;
        const on = related && related.has(l.from) && related.has(l.to) && (l.from === focus || l.to === focus);
        return <path key={`ln-${i}`} d={curve(a, b, 0.35)} className={`range-edge ${on ? "on" : ""}`} markerEnd="url(#arr)" style={{ opacity: related ? (on ? 1 : 0.06) : 0.35 }}>
          <title>{`${l.from}.${l.via} → ${l.to}`}</title></path>;
      })}
      {view.classes.map((c) => {
        const p = layout.get(c.name)!;
        const col = KIND_COLOR[c.kind] ?? KIND_COLOR.other;
        return (
          <g key={c.name} className={`orbit-node ${selected === c.name ? "sel" : ""}`} transform={`translate(${p.x},${p.y})`} style={{ opacity: dim(c.name) }}
            onMouseEnter={() => setHover(c.name)} onMouseLeave={() => setHover(null)} onClick={() => onSelect(c.name)}
            tabIndex={0} role="button" aria-label={`${c.name}, ${c.kind}${c.mapped_to ? `, mapped to ${c.mapped_to}` : ""}`}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") onSelect(c.name); }}>
            {c.mapped_to && <circle r={p.r + 6} className="mapped-halo" style={{ stroke: col }} />}
            <circle r={p.r} fill={c.layer === "core" ? "var(--surface-3)" : col} fillOpacity={c.layer === "core" ? 1 : 0.22} stroke={col} strokeWidth={c.abstract ? 1.2 : 2} strokeDasharray={c.abstract ? "3 3" : undefined} />
            {(() => {
              const inFocus = related?.has(c.name) || selected === c.name;
              if ((related && !inFocus) || (crowded.has(p.depth) && !inFocus)) return null;
              if (p.depth === 0) return <text y={p.r + 15} textAnchor="middle" className="orbit-label">{c.name}</text>;
              const a = Math.atan2(p.y - cy, p.x - cx), cos = Math.cos(a), off = p.r + 7;
              return <text x={cos * off} y={Math.sin(a) * off + 4} textAnchor={cos > 0.25 ? "start" : cos < -0.25 ? "end" : "middle"}
                dy={Math.abs(cos) <= 0.25 ? (Math.sin(a) > 0 ? 8 : -4) : 0} className="orbit-label">{c.name}</text>;
            })()}
          </g>);
      })}
    </svg>
  );
}

/** Class → semantic-model dataset → physical table, with flowing links. */
export function MappingFlow({ view, onSelect }: { view: OntoView; onSelect: (c: string) => void }) {
  const rows = view.mappings;
  const H = Math.max(200, rows.length * 58 + 40), W = 900;
  const y = (i: number) => 40 + i * 58;
  const kind = new Map(view.classes.map((c) => [c.name, c.kind]));
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="mapping-flow" role="img" aria-label="How ontology classes map to semantic-model datasets and physical tables">
      {["Ontology class", "Semantic model dataset", "Physical table"].map((t, i) => <text key={t} x={[90, 450, 790][i]} y={18} textAnchor="middle" className="mf-head">{t}</text>)}
      {rows.map((m, i) => {
        const col = KIND_COLOR[kind.get(m.class) ?? "other"];
        return (
          <g key={m.class} onClick={() => onSelect(m.class)} className="mf-row" role="button" tabIndex={0}
            onKeyDown={(e) => { if (e.key === "Enter") onSelect(m.class); }} aria-label={`${m.class} maps to ${m.dataset}`}>
            <path d={`M180,${y(i)} C 280,${y(i)} 280,${y(i)} 360,${y(i)}`} className="mf-link" style={{ stroke: col }} />
            <path d={`M540,${y(i)} C 620,${y(i)} 620,${y(i)} 700,${y(i)}`} className="mf-link" style={{ stroke: col, animationDelay: `${i * 120}ms` }} />
            <rect x={10} y={y(i) - 18} width={170} height={36} rx={9} className="mf-box" style={{ stroke: col }} />
            <text x={95} y={y(i) + 4} textAnchor="middle" className="mf-txt">{m.class}</text>
            <rect x={360} y={y(i) - 18} width={180} height={36} rx={9} className="mf-box" />
            <text x={450} y={y(i) - 1} textAnchor="middle" className="mf-txt mono">{m.dataset}</text>
            <text x={450} y={y(i) + 12} textAnchor="middle" className="mf-sub">key {m.primary.join(", ")}</text>
            <rect x={700} y={y(i) - 18} width={190} height={36} rx={9} className="mf-box dim" />
            <text x={795} y={y(i) + 4} textAnchor="middle" className="mf-txt mono">{m.table ?? "—"}</text>
          </g>);
      })}
    </svg>
  );
}
