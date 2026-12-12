import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

echarts.use([BarChart, LineChart, GridComponent, TooltipComponent, LegendComponent, CanvasRenderer]);

const PALETTE = ["#F96702", "#5B9BFF", "#2BB39A", "#A47CF3", "#E8A317"];

function css(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/** Result chart in the brand palette. Bars are sorted by the first series; values animate in. */
export function ResultChart({ type, x, series, rows, labels }: { type: "bar" | "line"; x: string; series: string[]; rows: Record<string, unknown>[]; labels?: Record<string, string> }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current!;
    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    const data = type === "bar" ? [...rows].sort((a, b) => Number(b[series[0]] ?? 0) - Number(a[series[0]] ?? 0)).slice(0, 30)
      : [...rows].sort((a, b) => String(a[x]).localeCompare(String(b[x])));
    const text = css("--text-muted"), grid = css("--border");
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    chart.setOption({
      animation: !reduce, animationDuration: 700, animationEasing: "cubicOut",
      color: PALETTE,
      grid: { left: 8, right: 16, top: series.length > 1 ? 34 : 14, bottom: 26, containLabel: true },
      legend: series.length > 1 ? { top: 0, textStyle: { color: text } } : undefined,
      tooltip: { trigger: "axis", backgroundColor: css("--surface-3"), borderColor: css("--border-strong"), textStyle: { color: css("--text") } },
      xAxis: { type: "category", name: labels?.[x] ?? x, nameLocation: "middle", nameGap: data.length > 6 ? 62 : 30, nameTextStyle: { color: text, fontSize: 11 },
        data: data.map((r) => String(r[x] ?? "∅")), axisLabel: { color: text, rotate: data.length > 6 ? 35 : 0, fontSize: 11, interval: 0, hideOverlap: false }, axisLine: { lineStyle: { color: grid } } },
      yAxis: { type: "value", axisLabel: { color: text, fontSize: 11 }, splitLine: { lineStyle: { color: grid, type: "dashed" } } },
      series: series.map((s, i) => ({
        name: labels?.[s] ?? s, type, data: data.map((r) => (r[s] == null ? null : Number(r[s]))), smooth: true, showSymbol: type === "line" && data.length < 40,
        barMaxWidth: 34, itemStyle: { borderRadius: type === "bar" ? [6, 6, 0, 0] : 0, color: PALETTE[i % PALETTE.length] },
        emphasis: { focus: "series" }, areaStyle: type === "line" && i === 0 ? { opacity: 0.12 } : undefined,
      })),
    });
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(el);
    return () => { ro.disconnect(); chart.dispose(); };
  }, [type, x, series, rows, labels]);
  return <div ref={ref} className="result-chart" role="img" aria-label={`${type} chart of ${series.join(", ")} by ${x}`} />;
}
