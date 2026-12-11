const STEPS = ["draft", "discovery", "review", "approved", "published", "active", "deprecated"];

/** The product lifecycle as a track: completed steps fill in, the current one glows. */
export function Lifecycle({ status }: { status: string }) {
  const idx = STEPS.indexOf(status);
  const pct = status === "deprecated" ? 100 : (idx / (STEPS.length - 2)) * 100;
  return (
    <div className="lifecycle" role="list" aria-label={`Lifecycle: ${status}`}>
      <div className="lc-rail"><div className="lc-fill" style={{ width: `${Math.min(100, pct)}%` }} /></div>
      {STEPS.map((s, i) => (
        <div role="listitem" key={s} className={`lc-step${i < idx ? " done" : ""}${i === idx ? " current" : ""}${s === "deprecated" ? " dep" : ""}`}>
          <span className="lc-dot" aria-hidden />
          <span className="lc-label">{s}</span>
        </div>
      ))}
    </div>
  );
}

/** A readiness ring: share of checks passed. */
export function Ring({ value, size = 76, label }: { value: number; size?: number; label: string }) {
  const r = size / 2 - 7, c = 2 * Math.PI * r;
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${label}: ${Math.round(value * 100)}%`} className="ring">
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--surface-3)" strokeWidth="7" />
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={value >= 1 ? "var(--ok)" : "var(--brand-orange)"} strokeWidth="7" strokeLinecap="round"
        strokeDasharray={c} strokeDashoffset={c * (1 - value)} transform={`rotate(-90 ${size / 2} ${size / 2})`} className="ring-arc" />
      <text x="50%" y="54%" textAnchor="middle" className="ring-text">{Math.round(value * 100)}%</text>
    </svg>
  );
}
