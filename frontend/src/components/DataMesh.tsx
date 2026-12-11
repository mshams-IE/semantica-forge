import { useEffect, useRef } from "react";

/** A slow-drifting network of data points behind the application: the "mesh" the product
 *  turns into knowledge. Purely decorative (aria-hidden), very low contrast, paused when the
 *  tab is hidden, and static when the user prefers reduced motion. */
export function DataMesh({ density = 70 }: { density?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, raf = 0, running = true;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    type P = { x: number; y: number; vx: number; vy: number; r: number; hot: boolean };
    let pts: P[] = [];
    const resize = () => {
      w = canvas.clientWidth; h = canvas.clientHeight;
      canvas.width = w * dpr; canvas.height = h * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const n = Math.round((w * h) / 1e6 * density);
      pts = Array.from({ length: n }, () => ({ x: Math.random() * w, y: Math.random() * h, vx: (Math.random() - .5) * .18, vy: (Math.random() - .5) * .18,
        r: Math.random() * 1.6 + .6, hot: Math.random() < .12 }));
    };
    const color = () => getComputedStyle(document.documentElement);
    const draw = () => {
      const cs = color();
      const orange = cs.getPropertyValue("--brand-orange").trim() || "#F96702";
      const line = document.documentElement.dataset.theme === "light" ? "14,26,43" : "143,163,191";
      ctx.clearRect(0, 0, w, h);
      const max = 130;
      for (let i = 0; i < pts.length; i++) {
        const a = pts[i];
        for (let j = i + 1; j < pts.length; j++) {
          const b = pts[j];
          const dx = a.x - b.x, dy = a.y - b.y, d = Math.hypot(dx, dy);
          if (d < max) {
            ctx.strokeStyle = a.hot && b.hot ? `${orange}${Math.round((1 - d / max) * 90).toString(16).padStart(2, "0")}` : `rgba(${line},${(1 - d / max) * 0.10})`;
            ctx.lineWidth = .7; ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
          }
        }
      }
      for (const p of pts) {
        ctx.fillStyle = p.hot ? orange : `rgba(${line},.35)`;
        ctx.globalAlpha = p.hot ? .8 : 1;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2); ctx.fill();
        ctx.globalAlpha = 1;
      }
    };
    const step = () => {
      if (!running) return;
      for (const p of pts) {
        p.x += p.vx; p.y += p.vy;
        if (p.x < -20) p.x = w + 20; if (p.x > w + 20) p.x = -20;
        if (p.y < -20) p.y = h + 20; if (p.y > h + 20) p.y = -20;
      }
      draw();
      raf = requestAnimationFrame(step);
    };
    resize();
    if (reduce) draw(); else raf = requestAnimationFrame(step);
    const onVis = () => { running = !document.hidden; if (running && !reduce) raf = requestAnimationFrame(step); else cancelAnimationFrame(raf); };
    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", onVis);
    return () => { running = false; cancelAnimationFrame(raf); window.removeEventListener("resize", resize); document.removeEventListener("visibilitychange", onVis); };
  }, [density]);
  return <canvas ref={ref} className="data-mesh" aria-hidden />;
}
