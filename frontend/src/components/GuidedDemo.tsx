import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Clock, MessageSquareQuote, Play, Presentation, Sparkles, X } from "lucide-react";
import { api, type JobSummary, type Me } from "../lib/api";
import { TOURS, type Tour, type TourStep } from "../lib/tours";
import { useSwitchWorkspace, useWorkspace } from "./Workspace";

type Mode = "guide" | "presenter";
interface Ctx { open: () => void; start: (tourId: string, mode: Mode) => void; active: boolean; }
const TourCtx = createContext<Ctx>({ open: () => {}, start: () => {}, active: false });
export const useGuidedDemo = () => useContext(TourCtx);

const SEEN = "sf-guided-demo-seen";
const read = (k: string) => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } };
const reduceMotion = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function findTarget(selectors?: string[]): Element | null {
  for (const s of selectors ?? []) {
    try {
      const el = document.querySelector(s);
      if (el && (el as HTMLElement).getClientRects().length) return el;
    } catch { /* an unsupported selector (e.g. :has in an old browser) is skipped */ }
  }
  return null;
}

/** Tracks an element's rectangle while it moves (scroll, resize, layout changes). */
function useRect(selectors: string[] | undefined, deps: unknown[]): DOMRect | null {
  const [rect, setRect] = useState<DOMRect | null>(null);
  useLayoutEffect(() => {
    let raf = 0, scrolled = false;
    const started = performance.now();
    const tick = () => {
      const el = findTarget(selectors);
      if (el && !scrolled) {   // a tall target scrolls to its top, leaving room for the card below or beside it
        el.scrollIntoView({ block: el.getBoundingClientRect().height > window.innerHeight * 0.6 ? "start" : "center", behavior: reduceMotion() ? "auto" : "smooth" });
        scrolled = true;
      }
      const r = el?.getBoundingClientRect() ?? null;
      setRect((old) => (old && r && Math.abs(old.x - r.x) < 0.5 && Math.abs(old.y - r.y) < 0.5 && Math.abs(old.width - r.width) < 0.5 && Math.abs(old.height - r.height) < 0.5) ? old : r);
      if (el || performance.now() - started < 6000) raf = requestAnimationFrame(tick);
    };
    setRect(null);
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return rect;
}

function Spotlight({ rect }: { rect: DOMRect | null }) {
  const pad = 8;
  const w = window.innerWidth, h = window.innerHeight;
  return (
    <svg className="gd-shade" width={w} height={h} aria-hidden>
      <defs>
        <mask id="gd-mask">
          <rect width={w} height={h} fill="white" />
          {rect && <rect x={rect.x - pad} y={rect.y - pad} width={rect.width + pad * 2} height={rect.height + pad * 2} rx={12} fill="black" className="gd-hole" />}
        </mask>
      </defs>
      <rect width={w} height={h} fill="rgba(4,10,22,.62)" mask="url(#gd-mask)" />
      {rect && <rect x={rect.x - pad} y={rect.y - pad} width={rect.width + pad * 2} height={rect.height + pad * 2} rx={12} className="gd-ring" />}
    </svg>
  );
}

function place(rect: DOMRect | null, cardW: number, cardH: number): React.CSSProperties {
  const w = window.innerWidth, h = window.innerHeight, gap = 18, m = 14;
  const cw = Math.min(cardW, w - 2 * m);
  if (!rect) return { left: Math.max(m, (w - cw) / 2), top: Math.max(m, (h - cardH) / 2) };
  const clampY = (y: number) => Math.min(Math.max(m, y), h - cardH - m);
  const clampX = (x: number) => Math.min(Math.max(m, x), w - cw - m);
  const midY = rect.top + rect.height / 2 - cardH / 2, midX = rect.left + rect.width / 2 - cw / 2;
  // beside, below, above, then the four corners; the first that leaves the target uncovered wins,
  // otherwise the one that covers the least of it
  const candidates = [
    { left: rect.right + gap, top: clampY(midY) }, { left: rect.left - gap - cw, top: clampY(midY) },
    { left: clampX(midX), top: rect.bottom + gap }, { left: clampX(midX), top: rect.top - gap - cardH },
    { left: w - cw - m, top: h - cardH - m }, { left: m, top: h - cardH - m }, { left: w - cw - m, top: m + 60 }, { left: m, top: m + 60 },
  ].filter((c) => c.left >= m - 0.5 && c.top >= m - 0.5 && c.left + cw <= w - m + 0.5 && c.top + cardH <= h - m + 0.5);
  const covered = (c: { left: number; top: number }) =>
    Math.max(0, Math.min(c.left + cw, rect.right) - Math.max(c.left, rect.left)) * Math.max(0, Math.min(c.top + cardH, rect.bottom) - Math.max(c.top, rect.top));
  const best = candidates.find((c) => covered(c) === 0) ?? candidates.sort((x, y) => covered(x) - covered(y))[0];
  return best ? { ...best, maxWidth: w - 2 * m } : { left: m, top: h - cardH - m, maxWidth: w - 2 * m };
}

function useElapsed(on: boolean) {
  const [t0] = useState(() => Date.now());
  const [, force] = useState(0);
  useEffect(() => { if (!on) return; const i = setInterval(() => force((x) => x + 1), 1000); return () => clearInterval(i); }, [on]);
  const s = Math.floor((Date.now() - t0) / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function DemoInstaller({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const packs = useQuery({ queryKey: ["gd-packs"], queryFn: () => api.get<{ id: string; installed?: boolean }[]>("/api/demo/packs") });
  const [job, setJob] = useState<string | null>(null);
  const [state, setState] = useState<"idle" | "running" | "done" | "failed">("idle");
  const installed = packs.data?.find((p) => p.id === "refinery")?.installed;
  useEffect(() => {
    if (!job) return;
    const i = setInterval(async () => {
      const j = await api.get<JobSummary>(`/api/jobs/${job}`);
      if (j.status === "succeeded") { setState("done"); clearInterval(i); qc.invalidateQueries(); onDone(); }
      if (["failed", "cancelled"].includes(j.status)) { setState("failed"); clearInterval(i); }
    }, 700);
    return () => clearInterval(i);
  }, [job]); // eslint-disable-line react-hooks/exhaustive-deps
  if (packs.isLoading) return <div className="faint" style={{ fontSize: 13 }}>Checking the demo data…</div>;
  if (installed || state === "done") return <div className="gd-ok">✓ Demo data is installed</div>;
  return (
    <button className="btn primary sm" disabled={state === "running"} onClick={async () => {
      setState("running");
      try { const r = await api.post<{ job: string }>("/api/demo/packs/refinery/install"); setJob(r.job); } catch { setState("failed"); }
    }}>{state === "running" ? "Installing…" : state === "failed" ? "Retry the install" : "Install the demo data"}</button>
  );
}

function Card({ tour, steps, index, mode, setMode, go, close }: {
  tour: Tour; steps: TourStep[]; index: number; mode: Mode; setMode: (m: Mode) => void; go: (i: number) => void; close: () => void;
}) {
  const step = steps[index];
  const nav = useNavigate();
  const [ran, setRan] = useState(false);
  const [showNotes, setShowNotes] = useState(mode === "presenter");
  useEffect(() => { setRan(false); }, [index]);
  useEffect(() => { setShowNotes(mode === "presenter"); }, [mode]);
  const spot = ran && step.after ? step.after : step.target;
  const rect = useRect(spot, [index, ran, spot?.join("|")]);
  const resultShown = ran && !!step.after && !!findTarget(step.after) && !!rect;
  const cardRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 400, h: 300 });
  useLayoutEffect(() => { const r = cardRef.current?.getBoundingClientRect(); if (r) setSize({ w: r.width, h: r.height }); }, [index, showNotes, ran]);
  const nextRef = useRef<HTMLButtonElement>(null);
  useEffect(() => { nextRef.current?.focus({ preventScroll: true }); }, [index]);
  const elapsed = useElapsed(mode === "presenter");
  const last = index === steps.length - 1;
  const chapters = useMemo(() => [...new Set(steps.map((s) => s.chapter))], [steps]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.closest("input, textarea, select")) return;
      if (e.key === "Escape") close();
      else if (e.key === "ArrowRight" || e.key === "PageDown") { e.preventDefault(); if (last) close(); else go(index + 1); }
      else if (e.key === "ArrowLeft" || e.key === "PageUp") { e.preventDefault(); if (index) go(index - 1); }
      else if (e.key.toLowerCase() === "n") setShowNotes((v) => !v);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [index, last, go, close]);

  const run = () => {
    if (step.action?.kind === "go") { nav(step.action.to); setRan(true); }
  };
  return (
    <>
      <Spotlight rect={rect} />
      <div ref={cardRef} className={`gd-card ${mode}`} style={place(rect, size.w, size.h)} role="dialog" aria-modal="false" aria-labelledby="gd-title" aria-describedby="gd-body">
        <div className="gd-top">
          <span className="gd-chapter">{step.chapter}</span><span className="spacer" />
          {mode === "presenter" && <span className="gd-timer" title="Time since the demo started"><Clock size={12} /> {elapsed}</span>}
          <span className="gd-count">{index + 1} / {steps.length}</span>
          <button className="icon-btn" onClick={close} aria-label="Close the guided demo"><X size={16} /></button>
        </div>
        <h3 id="gd-title">{step.title}</h3>
        <p id="gd-body">{step.body}</p>
        {step.action?.kind === "install-demo" && <DemoInstaller onDone={() => {}} />}
        {step.action?.kind === "go" && <button className="btn primary sm gd-action" onClick={run} disabled={ran}><Play size={14} /> {!ran ? step.action.label : resultShown ? "Done: the result is highlighted" : "Running live…"}</button>}
        {step.notes && step.notes.length > 0 && (showNotes
          ? <div className="gd-notes" aria-label="Presenter notes"><div className="gd-notes-h"><MessageSquareQuote size={13} /> Presenter notes</div><ul>{step.notes.map((n) => <li key={n}>{n}</li>)}</ul></div>
          : <button className="gd-link" onClick={() => setShowNotes(true)}>Show presenter notes (N)</button>)}
        <div className="gd-progress" aria-hidden>{chapters.map((c) => {
          const idx = steps.findIndex((s) => s.chapter === c);
          const done = steps[index].chapter === c ? "on" : idx < index ? "done" : "";
          return <button key={c} className={`gd-pip ${done}`} title={c} onClick={() => go(idx)} tabIndex={-1} />;
        })}</div>
        <div className="gd-foot">
          <button className="btn ghost sm" onClick={() => setMode(mode === "guide" ? "presenter" : "guide")} title="Presenter mode shows talking points and a timer">
            <Presentation size={14} /> {mode === "guide" ? "Presenter mode" : "Guide mode"}</button>
          <span className="spacer" />
          <button className="btn ghost sm" onClick={() => go(index - 1)} disabled={!index} aria-label="Previous step"><ChevronLeft size={15} /> Back</button>
          <button ref={nextRef} className="btn primary sm" onClick={() => (last ? close() : go(index + 1))}>{last ? "Finish" : <>Next <ChevronRight size={15} /></>}</button>
        </div>
        <div className="gd-hint">{tour.title} · ← → to move · Esc to leave</div>
      </div>
    </>
  );
}

function Chooser({ onStart, onClose, blocked }: { onStart: (id: string, mode: Mode) => void; onClose: () => void; blocked?: string }) {
  const [mode, setMode] = useState<Mode>("guide");
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, [onClose]);
  return (
    <div className="gd-backdrop" onClick={onClose}>
      <div className="gd-chooser" role="dialog" aria-modal="true" aria-labelledby="gd-choose-title" onClick={(e) => e.stopPropagation()}>
        <div className="row"><Sparkles size={18} style={{ color: "var(--accent-text)" }} /><h2 id="gd-choose-title">Guided demo</h2><span className="spacer" />
          <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={16} /></button></div>
        <p className="muted" style={{ fontSize: 13.5 }}>A walkthrough of the app in the Demo workspace, on synthetic data. It moves between pages, highlights what matters and runs real questions. Starting a tour switches to Demo; Live is untouched.</p>
        {blocked && <div className="notice warn" role="alert" style={{ fontSize: 13 }}>{blocked}</div>}
        <div className="seg" role="radiogroup" aria-label="How to run it">
          <button role="radio" aria-checked={mode === "guide"} className={mode === "guide" ? "on" : ""} onClick={() => setMode("guide")}>Guide me</button>
          <button role="radio" aria-checked={mode === "presenter"} className={mode === "presenter" ? "on" : ""} onClick={() => setMode("presenter")}><Presentation size={13} /> I'm presenting</button>
        </div>
        <div className="faint" style={{ fontSize: 12 }}>{mode === "guide" ? "Short explanations for a first look." : "Adds talking points and a timer. Use the arrow keys or a presentation clicker; N shows or hides the notes."}</div>
        <div className="gd-tours">{TOURS.map((t) => (
          <button key={t.id} className="gd-tour" disabled={!!blocked} onClick={() => onStart(t.id, mode)}>
            <div className="row" style={{ gap: 8 }}><b>{t.title}</b><span className="spacer" /><span className="badge">{t.minutes} min · {t.steps.length} steps</span></div>
            <div className="faint" style={{ fontSize: 12 }}>{t.audience}</div>
            <div className="muted" style={{ fontSize: 13 }}>{t.summary}</div>
            <div className="gd-start">Start <ChevronRight size={14} /></div>
          </button>))}</div>
      </div>
    </div>
  );
}

export function GuidedDemoProvider({ children }: { children: ReactNode }) {
  const nav = useNavigate();
  const loc = useLocation();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/api/me") });
  const ws = useWorkspace();
  const sw = useSwitchWorkspace();
  const blocked = ws.data && !ws.data.available.includes("demo")
    ? "The guided demo runs in the Demo workspace, which isn't open to you. An administrator can grant the Demo presenter role." : undefined;
  const [choosing, setChoosing] = useState(false);
  const [run, setRun] = useState<{ tour: Tour; index: number; mode: Mode } | null>(null);
  const [invite, setInvite] = useState(false);

  // First visit: offer the quick tour (not under browser automation, where it would cover the page being tested).
  useEffect(() => { if (!read(SEEN) && !loc.pathname.startsWith("/setup") && !navigator.webdriver && !blocked) { const t = setTimeout(() => setInvite(true), 1200); return () => clearTimeout(t); } }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const steps = useMemo(() => {
    if (!run) return [];
    const roles = me.data?.roles ?? [];
    const ok = (s: TourStep) => !s.requires || roles.includes("admin") || (s.requires === "reviewer" && roles.some((r) => r === "reviewer" || r === "modeler"));
    return run.tour.steps.filter(ok);
  }, [run, me.data]);

  const go = useCallback((i: number) => {
    if (!run || i < 0 || i >= steps.length) return;
    const route = steps[i].route;
    if (route) {
      const [path] = route.split("?");
      if (loc.pathname !== path || (route.includes("?") && !steps[i].action)) nav(route);
    }
    setRun({ ...run, index: i });
  }, [run, steps, loc.pathname, nav]);

  const start = useCallback(async (id: string, mode: Mode) => {
    const tour = TOURS.find((t) => t.id === id)!;
    if (blocked) { setChoosing(true); return; }
    write(SEEN, "1");
    setChoosing(false); setInvite(false);
    if (ws.data?.current !== "demo") await sw.mutateAsync("demo");      // tours tell the story on the demo packs
    setRun({ tour, index: 0, mode });
    if (tour.steps[0].route) nav(tour.steps[0].route);
  }, [nav, blocked, ws.data, sw]);

  const close = useCallback(() => { setRun(null); write(SEEN, "1"); }, []);
  const ctx = useMemo<Ctx>(() => ({ open: () => setChoosing(true), start, active: !!run }), [start, run]);

  return (
    <TourCtx.Provider value={ctx}>
      {children}
      {invite && !run && !choosing && (
        <div className="gd-invite" role="complementary" aria-label="Guided demo invitation">
          <Sparkles size={18} style={{ color: "var(--accent-text)" }} />
          <div><b>New here?</b><div className="faint" style={{ fontSize: 12.5 }}>Take the 3-minute guided tour.</div></div>
          <button className="btn primary sm" onClick={() => start("quick", "guide")}>Start the tour</button>
          <button className="btn ghost sm" onClick={() => setChoosing(true)}>More</button>
          <button className="icon-btn" aria-label="Dismiss" onClick={() => { setInvite(false); write(SEEN, "1"); }}><X size={15} /></button>
        </div>)}
      {choosing && <Chooser onStart={start} onClose={() => setChoosing(false)} blocked={blocked} />}
      {run && steps.length > 0 && <Card key={run.tour.id} tour={run.tour} steps={steps} index={Math.min(run.index, steps.length - 1)} mode={run.mode}
        setMode={(m) => setRun({ ...run, mode: m })} go={go} close={close} />}
    </TourCtx.Provider>
  );
}

export function GuidedDemoButton() {
  const { open, active } = useGuidedDemo();
  return (
    <button className="btn ghost gd-launch" onClick={open} disabled={active} aria-label="Guided demo">
      <Presentation size={17} /><span className="gd-launch-label">Guided demo</span>
    </button>
  );
}
