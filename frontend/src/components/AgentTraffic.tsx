import { useEffect, useMemo, useRef } from "react";
import type { AuditItem } from "../lib/api";

/** Live picture of agent traffic: agents → authenticated MCP gateway → Helios → warehouse.
 *  Each recent call is a pulse travelling the path; denied calls stop at the gateway. Pure SVG. */
export function AgentTraffic({ events }: { events: AuditItem[] }) {
  const calls = useMemo(() => events.filter((e) => e.action.startsWith("mcp.call.")).slice(0, 24), [events]);
  const agents = useMemo(() => {
    const seen = new Map<string, number>();
    for (const e of calls) {
      const k = String((e.details?.token as string) ?? e.details?.channel ?? "agent");
      seen.set(k, (seen.get(k) ?? 0) + 1);
    }
    return [...seen.entries()].slice(0, 5);
  }, [calls]);
  const svg = useRef<SVGSVGElement>(null);
  const reduce = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const W = 880, H = 260, gx = 370, hx = 580, wx = 780, cy = 130;
  const ay = (i: number, n: number) => (n <= 1 ? cy : 40 + (i * (H - 80)) / (n - 1));
  const lanes = agents.length ? agents : [["no calls yet", 0] as [string, number]];

  useEffect(() => {
    if (reduce || !svg.current) return;
    const root = svg.current;
    const timers: number[] = [];
    const burst = () => calls.slice(0, 12).forEach((c, i) => {
      timers.push(window.setTimeout(() => {
        const lane = Math.max(0, lanes.findIndex(([k]) => k === String((c.details?.token as string) ?? c.details?.channel ?? "agent")));
        const y0 = ay(lane, lanes.length);
        const denied = c.outcome !== "ok";
        const dot = document.createElementNS("http://www.w3.org/2000/svg", "circle");
        dot.setAttribute("r", "5");
        dot.setAttribute("class", denied ? "pulse-dot denied" : c.action.endsWith("run_query") || c.action.endsWith("ask_question") ? "pulse-dot query" : "pulse-dot");
        root.appendChild(dot);
        const pts: [number, number][] = denied ? [[130, y0], [gx, cy]] : [[130, y0], [gx, cy], [hx, cy], [wx, cy]];
        const anim = dot.animate(pts.map(([x, y]) => ({ transform: `translate(${x}px, ${y}px)` })), { duration: denied ? 900 : 1800, easing: "ease-in-out" });
        anim.onfinish = () => dot.remove();
      }, i * 420));
    });
    burst();
    const loop = window.setInterval(burst, 7000);   // replay recent traffic so the picture stays alive
    return () => { timers.forEach(clearTimeout); clearInterval(loop); root.querySelectorAll(".pulse-dot").forEach((d) => d.remove()); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calls, reduce]);

  const ok = calls.filter((c) => c.outcome === "ok").length;
  const denied = calls.length - ok;
  return (
    <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="agent-traffic" role="img"
      aria-label={`Recent agent traffic: ${ok} allowed and ${denied} denied calls through the authenticated MCP gateway`}>
      <defs>
        <linearGradient id="at-line" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2={W} y2="0"><stop offset="0" stopColor="var(--brand-orange)" stopOpacity=".15" /><stop offset="1" stopColor="var(--brand-orange)" stopOpacity=".7" /></linearGradient>
        <radialGradient id="at-glow"><stop offset="0" stopColor="var(--brand-orange)" stopOpacity=".45" /><stop offset="1" stopColor="var(--brand-orange)" stopOpacity="0" /></radialGradient>
      </defs>
      {lanes.map(([k, n], i) => {
        const y = ay(i, lanes.length);
        return (
          <g key={k}>
            <path d={`M130 ${y} C 240 ${y}, 260 ${cy}, ${gx - 62} ${cy}`} stroke="url(#at-line)" strokeWidth="2" fill="none" className="flow-line" />
            <rect x="8" y={y - 17} width="122" height="34" rx="9" className="at-node" />
            <text x="69" y={y + 4} textAnchor="middle" className="at-label">{k.length > 14 ? k.slice(0, 13) + "…" : k}</text>
            {n > 0 && <text x="124" y={y - 20} textAnchor="end" className="at-count">{n}</text>}
          </g>);
      })}
      <path d={`M${gx + 62} ${cy} L ${hx - 50} ${cy}`} stroke="url(#at-line)" strokeWidth="2.5" className="flow-line" />
      <path d={`M${hx + 50} ${cy} L ${wx - 50} ${cy}`} stroke="url(#at-line)" strokeWidth="2.5" className="flow-line" />
      <circle cx={gx} cy={cy} r="88" fill="url(#at-glow)" className={reduce ? "" : "breathe"} />
      <g>
        <polygon points={hex(gx, cy, 62)} className="at-gate" />
        <text x={gx} y={cy - 4} textAnchor="middle" className="at-title">MCP gateway</text>
        <text x={gx} y={cy + 13} textAnchor="middle" className="at-sub">token · role · policy</text>
      </g>
      <g><rect x={hx - 50} y={cy - 30} width="100" height="60" rx="12" className="at-node strong" />
        <text x={hx} y={cy - 3} textAnchor="middle" className="at-title">Helios</text><text x={hx} y={cy + 14} textAnchor="middle" className="at-sub">compile · govern</text></g>
      <g><rect x={wx - 50} y={cy - 30} width="100" height="60" rx="12" className="at-node" />
        <text x={wx} y={cy - 3} textAnchor="middle" className="at-title">Warehouse</text><text x={wx} y={cy + 14} textAnchor="middle" className="at-sub">runs as the user</text></g>
      <text x={gx} y={H - 14} textAnchor="middle" className="at-sub">{ok} allowed · {denied} denied (last {calls.length} calls)</text>
    </svg>
  );
}

function hex(cx: number, cy: number, r: number) {
  return Array.from({ length: 6 }, (_, i) => {
    const a = (Math.PI / 3) * i + Math.PI / 6;
    return `${cx + r * Math.cos(a)},${cy + r * Math.sin(a)}`;
  }).join(" ");
}
