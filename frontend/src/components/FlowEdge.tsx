import { BaseEdge, EdgeLabelRenderer, getBezierPath, type Edge, type EdgeProps } from "@xyflow/react";

export type FlowEdgeData = {
  color: string; weight: number; dashed: boolean; particles: number; orphans: number; label: string; pill: string | null;
  focused: boolean; hover?: boolean; dim: boolean; reduce: boolean;
};

/** A relationship as moving data: particles travel from the referring table to the key it
 *  matches, more of them the more values match; orphan values fall away at the source. */
export function FlowEdge({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data, markerEnd }: EdgeProps<Edge<FlowEdgeData>>) {
  const d = data!;
  const [path, lx, ly] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition });
  const opacity = d.dim ? 0.12 : 1;
  return (
    <>
      {d.focused && <BaseEdge id={`${id}-glow`} path={path} style={{ stroke: d.color, strokeWidth: 10, opacity: 0.18 }} />}
      <BaseEdge id={id} path={path} markerEnd={markerEnd}
        style={{ stroke: d.color, strokeWidth: d.weight, strokeDasharray: d.dashed ? "6 5" : undefined, opacity, transition: "opacity 200ms" }} />
      {!d.reduce && !d.dim && Array.from({ length: d.particles }).map((_, k) => (
        <circle key={k} r={k % 2 ? 2.2 : 3.2} fill={d.color} style={{ filter: `drop-shadow(0 0 4px ${d.color})` }}>
          <animateMotion dur={`${3.2 - Math.min(1.4, d.weight * 0.3)}s`} begin={`${(k * 3) / Math.max(1, d.particles)}s`} repeatCount="indefinite" path={path} />
        </circle>
      ))}
      {!d.reduce && !d.dim && d.orphans > 0 && Array.from({ length: Math.min(3, d.orphans) }).map((_, k) => (
        <circle key={`o${k}`} cx={sourceX + 6} cy={sourceY} r={2.2} fill="var(--fail)" className="orphan-drop" style={{ animationDelay: `${k * 0.9}s` }} />
      ))}
      {d.pill && (
        <EdgeLabelRenderer>
          <div className={`edge-pill${d.focused ? " on" : ""}${d.focused || d.hover ? " full" : ""}`} title={d.label} style={{ transform: `translate(-50%, -50%) translate(${lx}px, ${ly}px)`, opacity, borderColor: d.color }}>
            <span className="mono">{d.label}</span><b style={{ color: d.color }}>{d.pill}</b>
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
