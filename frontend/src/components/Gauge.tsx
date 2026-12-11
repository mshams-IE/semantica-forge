/** Animated ring gauge for trust scores (0–100). */
export function Gauge({ value, label, sub, tone }: { value: number | null; label: string; sub?: string; tone?: "ok" | "warn" | "fail" }) {
  const r = 46, c = 2 * Math.PI * r;
  const v = value == null ? 0 : Math.max(0, Math.min(100, value));
  const color = tone === "fail" ? "var(--fail)" : tone === "warn" ? "var(--warn)" : value == null ? "var(--text-faint)" : "var(--brand-orange)";
  return (
    <div className="gauge card" role="img" aria-label={`${label}: ${value == null ? "not measured" : `${Math.round(v)}%`}`}>
      <svg viewBox="0 0 120 120" width="120" height="120">
        <circle cx="60" cy="60" r={r} className="g-track" />
        <circle cx="60" cy="60" r={r} className="g-fill" style={{ stroke: color, strokeDasharray: c, strokeDashoffset: c * (1 - v / 100) }} transform="rotate(-90 60 60)" />
        <text x="60" y="68" textAnchor="middle" className="g-val">{value == null ? "—" : `${Math.round(v)}%`}</text>
      </svg>
      <div className="g-label">{label}</div>
      {sub && <div className="g-sub">{sub}</div>}
    </div>
  );
}
