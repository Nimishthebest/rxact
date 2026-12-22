import { useEffect, useRef, useState } from "react";
import type { Part } from "@/lib/api";

interface Point { time: number; value: number; date: string; text: string }
interface Series { label: string; percent: boolean; points: Point[] }

/** One measure over time and nothing else: worth a line. Anything else stays a table. */
export function seriesOf(part: Part): Series | null {
  const { headers, rows, cells } = part;
  const date = headers.findIndex((h) => h.kind === "date"), measure = headers.findIndex((h) => h.measure);
  if (headers.length !== 2 || date < 0 || measure < 0 || date === measure || rows.length < 3 || part.truncated) return null;
  const points = rows.map((r, i) => ({ time: Date.parse(String(r[date])), value: r[measure] === null ? NaN : Number(r[measure]), date: cells[i][date], text: cells[i][measure] }));
  if (points.some((p) => Number.isNaN(p.time) || Number.isNaN(p.value) || p.value < 0)) return null;
  points.sort((a, b) => a.time - b.time);
  if (points.some((p, i) => i && p.time === points[i - 1].time)) return null;
  return { label: headers[measure].label, percent: headers[measure].kind === "percent", points };
}

/** Round steps from zero to just above the highest value. */
function ticksFor(max: number) {
  const raw = (max || 1) / 4, size = 10 ** Math.floor(Math.log10(raw));
  const step = size * [1, 2, 2.5, 5, 10].find((m) => m * size >= raw * 0.999)!;
  return Array.from({ length: Math.ceil(max / step - 1e-9) + 1 || 1 }, (_, i) => i * step);
}

const HEIGHT = 260, TOP = 16, BOTTOM = 32, LEFT = 52;

export function LineChart({ series: { label, percent, points } }: { series: Series }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);

  const last = points[points.length - 1], ticks = ticksFor(Math.max(...points.map((p) => p.value))), top = ticks[ticks.length - 1] || 1;
  const right = 20 + last.text.length * 8;                                   // room for the last value
  const x = (p: Point) => LEFT + ((p.time - points[0].time) / (last.time - points[0].time)) * (width - LEFT - right);
  const y = (v: number) => TOP + (1 - v / top) * (HEIGHT - TOP - BOTTOM);
  const tick = (v: number) => (percent ? `${+(v * 100).toFixed(2)}%` : new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(v));
  const every = Math.ceil((points.length * 84) / Math.max(1, width - LEFT - right));     // date labels that fit
  const path = points.map((p) => `${x(p)} ${y(p.value)}`).join("L");
  const active = at === null ? null : points[at];
  const move = (by: number) => setAt((i) => Math.max(0, Math.min(points.length - 1, i === null ? (by > 0 ? 0 : points.length - 1) : i + by)));

  return (
    <div ref={box} className="relative">
      <p className="type-ui mb-2 font-semibold">{label}</p>
      <div className="relative" style={{ height: HEIGHT }}>
        {width > 0 && (
          <svg width={width} height={HEIGHT} role="img" tabIndex={0} className="type-small block touch-pan-y fill-muted-foreground"
            aria-label={`${label}, from ${points[0].text} (${points[0].date}) to ${last.text} (${last.date}). Use the left and right arrow keys to read each value.`}
            onPointerMove={(e) => {
              const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
              setAt(points.reduce((best, p, i) => (Math.abs(x(p) - px) < Math.abs(x(points[best]) - px) ? i : best), 0));
            }}
            onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
            onKeyDown={(e) => { const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (by) { e.preventDefault(); move(by); } }}>
            {ticks.map((v) => <g key={v}><line x1={LEFT} x2={width - right} y1={y(v)} y2={y(v)} className="stroke-border" /><text x={LEFT - 10} y={y(v) + 4} textAnchor="end">{tick(v)}</text></g>)}
            {points.map((p, i) => (points.length - 1 - i) % every === 0 && x(p) - LEFT > (i ? 30 : -1) && <text key={p.time} x={x(p)} y={HEIGHT - 8} textAnchor="middle">{p.date}</text>)}
            {active && <line x1={x(active)} x2={x(active)} y1={TOP} y2={y(0)} className="stroke-input" />}
            <path d={`M${path}`} fill="none" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" className="stroke-chart-1" />
            <circle cx={x(active ?? last)} cy={y((active ?? last).value)} r={5} strokeWidth={2} className="fill-chart-1 stroke-background" />
            {!active && <text x={x(last) + 12} y={y(last.value) + 5} className="type-ui fill-foreground font-semibold">{last.text}</text>}
          </svg>
        )}
        {active && (
          <div role="status" className="type-small pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border bg-popover px-3 py-2 whitespace-nowrap text-popover-foreground shadow-raised"
            style={{ left: Math.max(60, Math.min(width - 60, x(active))), top: Math.max(56, y(active.value) - 14) }}>
            <b className="type-ui block font-semibold">{active.text}</b>{active.date}
          </div>
        )}
      </div>
    </div>
  );
}
