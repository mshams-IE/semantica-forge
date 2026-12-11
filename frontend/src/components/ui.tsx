import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { AlertTriangle, CheckCircle2, CircleDashed, Inbox, Lock, RefreshCw, XCircle } from "lucide-react";
import { ApiError, type Check } from "../lib/api";

export function Logo({ size = 34 }: { size?: number }) {
  // A hexagon of six data nodes joined to one core: scattered sources forged into one structure.
  const pts = [[20, 3.5], [34.3, 11.75], [34.3, 28.25], [20, 36.5], [5.7, 28.25], [5.7, 11.75]];
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" role="img" aria-label="Semantic Forge" className="logo">
      <defs>
        <radialGradient id="sf-core" cx="50%" cy="50%" r="50%"><stop offset="0" stopColor="var(--brand-ember)" /><stop offset="1" stopColor="var(--brand-orange)" /></radialGradient>
      </defs>
      <path d={`M${pts.map((p) => p.join(" ")).join(" L")}Z`} fill="none" stroke="var(--brand-orange)" strokeWidth="2" strokeLinejoin="round" />
      {pts.map(([x, y], i) => <line key={i} x1="20" y1="20" x2={x} y2={y} stroke="var(--brand-orange)" strokeWidth="1.4" opacity={i % 2 ? 0.55 : 1} />)}
      {pts.map(([x, y], i) => <circle key={`n${i}`} cx={x} cy={y} r="2.6" fill="var(--bg)" stroke="var(--brand-orange)" strokeWidth="1.8" />)}
      <circle cx="20" cy="20" r="4.4" fill="url(#sf-core)" className="logo-core" />
    </svg>
  );
}

export function PageHead({ eyebrow, title, children, actions }: { eyebrow?: string; title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-head">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {children && <p>{children}</p>}
      </div>
      <div className="spacer" />
      {actions && <div className="row wrap">{actions}</div>}
    </header>
  );
}

export function Loading({ lines = 3, label = "Loading" }: { lines?: number; label?: string }) {
  return (
    <div className="stack tight" role="status" aria-live="polite">
      <span className="sr-only">{label}…</span>
      {Array.from({ length: lines }).map((_, i) => <div key={i} className="skeleton" style={{ height: 18, width: `${90 - i * 12}%` }} />)}
    </div>
  );
}

export function Empty({ title, children, action, icon }: { title: string; children?: ReactNode; action?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="state">
      <div className="icon">{icon ?? <Inbox size={22} />}</div>
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: unknown; retry?: () => void }) {
  if (error instanceof ApiError && error.status === 403) return <Denied message={error.message} />;
  const msg = error instanceof Error ? error.message : String(error);
  const rid = error instanceof ApiError ? error.requestId : undefined;
  return (
    <div className="state error" role="alert">
      <div className="icon"><XCircle size={22} /></div>
      <h3>Something went wrong</h3>
      <p>{msg}</p>
      {rid && <p className="faint mono">Request {rid}</p>}
      {retry && <button className="btn" onClick={retry}><RefreshCw size={15} /> Try again</button>}
    </div>
  );
}

export function Denied({ message }: { message?: string }) {
  return (
    <div className="state denied" role="alert">
      <div className="icon"><Lock size={22} /></div>
      <h3>You don't have access to this</h3>
      <p>{message ?? "Ask an administrator for the role this page needs."}</p>
    </div>
  );
}

const STATUS = {
  ok: { cls: "ok", icon: CheckCircle2, label: "OK" },
  warning: { cls: "warn", icon: AlertTriangle, label: "Warning" },
  failed: { cls: "fail", icon: XCircle, label: "Failed" },
  skipped: { cls: "", icon: CircleDashed, label: "Skipped" },
} as const;

export function StatusBadge({ status, children }: { status: keyof typeof STATUS; children?: ReactNode }) {
  const s = STATUS[status] ?? STATUS.skipped;
  const Icon = s.icon;
  return <span className={`badge ${s.cls}`}><Icon size={13} aria-hidden /> {children ?? s.label}</span>;
}

export function ChecksList({ checks }: { checks: Check[] }) {
  return (
    <div className="checks">
      {checks.map((c) => {
        const s = STATUS[c.status] ?? STATUS.skipped;
        const Icon = s.icon;
        return (
          <div className="check-row" key={c.id}>
            <Icon size={18} aria-label={s.label} style={{ color: `var(--${s.cls || "text-faint"})` }} />
            <div>
              <div style={{ fontWeight: 550 }}>{c.label}</div>
              {c.detail && <div className="muted" style={{ fontSize: 13, wordBreak: "break-word" }}>{c.detail}</div>}
              {c.hint && c.status !== "ok" && <div className="hint">{c.hint}</div>}
            </div>
            <span className="faint mono" style={{ fontSize: 12 }}>{c.ms != null ? `${c.ms} ms` : ""}</span>
          </div>
        );
      })}
    </div>
  );
}

/** Numbers count up when they first appear or change (instant with reduced motion). */
export function CountUp({ to }: { to: number }) {
  const [v, setV] = useState(to);
  const from = useRef(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { setV(to); return; }
    const start = performance.now(), a = from.current, dur = 900;
    let raf = 0;
    const tick = (now: number) => {
      const k = Math.min(1, (now - start) / dur), e = 1 - Math.pow(1 - k, 3);
      setV(Math.round(a + (to - a) * e));
      if (k < 1) raf = requestAnimationFrame(tick); else from.current = to;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return <>{v.toLocaleString()}</>;
}

export function Kpi({ label, value, sub, meter }: { label: string; value: ReactNode; sub?: ReactNode; meter?: number | null }) {
  return (
    <div className="card kpi">
      <span className="label">{label}</span>
      <span className="value">{typeof value === "number" ? <CountUp to={value} /> : value}</span>
      {meter != null && <div className="meter" aria-hidden><span style={{ width: `${Math.round(meter * 100)}%` }} /></div>}
      {sub && <span className="sub">{sub}</span>}
    </div>
  );
}

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

// ---------------------------------------------------------------- toasts
type Toast = { id: number; text: string };
const ToastCtx = createContext<(text: string) => void>(() => {});
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((text: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toast-host" role="status" aria-live="polite">
        {toasts.map((t) => <div key={t.id} className="toast">{t.text}</div>)}
      </div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);
