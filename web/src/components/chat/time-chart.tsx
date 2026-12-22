import { useEffect, useId, useRef, useState } from "react";
import { FILL, Legend, STROKE } from "@/components/chat/series";
import type { TimeData } from "@/lib/charts";
import { cn } from "@/lib/utils";

/** Round steps from zero to just above the highest value. */
function ticksFor(max: number) {
  const raw = (max || 1) / 4, size = 10 ** Math.floor(Math.log10(raw));
  const step = size * [1, 2, 2.5, 5, 10].find((m) => m * size >= raw * 0.999)!;
  return Array.from({ length: Math.ceil(max / step - 1e-9) + 1 || 1 }, (_, i) => i * step);
}

const HEIGHT = 300, TOP = 16, BOTTOM = 32, LEFT = 52;

/** Values over time: one line per series, or the series stacked into one column per date. */
export function TimeChart({ data: { title, percent, dates, series }, stacked }: { data: TimeData; stacked?: boolean }) {
  const id = useId(), box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);

  const n = dates.length, one = series.length === 1;
  const end = one ? series[0].values[n - 1] : null;                          // one line: its last value is written beside it
  const right = end ? 20 + end.text.length * 8 : stacked ? 4 : 28;
  const plot = Math.max(1, width - LEFT - right), slot = plot / n;
  const x = (i: number) => LEFT + (stacked ? (i + 0.5) * slot : ((dates[i].time - dates[0].time) / (dates[n - 1].time - dates[0].time)) * plot);
  const amount = (s: number, i: number) => series[s].values[i]?.value ?? 0;
  const below = (s: number, i: number) => series.slice(0, s).reduce((sum, _, k) => sum + amount(k, i), 0);
  const highest = Math.max(...dates.map((_, i) => (stacked ? below(series.length, i) : Math.max(...series.map((_, s) => amount(s, i))))));
  const ticks = ticksFor(highest), top = ticks[ticks.length - 1] || 1;
  const y = (v: number) => TOP + (1 - v / top) * (HEIGHT - TOP - BOTTOM);
  const tick = (v: number) => (percent ? `${+(v * 100).toFixed(2)}%` : new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(v));
  const every = Math.ceil((n * 84) / plot);                                  // date labels that fit
  const bar = Math.min(44, slot * 0.7);
  const fill = one ? ["fill-chart-1"] : FILL, stroke = one ? ["stroke-chart-1"] : STROKE;
  const path = (s: number) => series[s].values.map((v, i, all) => (v ? `${i && all[i - 1] ? "L" : "M"}${x(i)} ${y(v.value)}` : "")).join("");
  const move = (by: number) => setAt((i) => Math.max(0, Math.min(n - 1, i === null ? (by > 0 ? 0 : n - 1) : i + by)));

  return (
    <div ref={box}>
      <p className="type-ui mb-2 font-semibold">{title}</p>
      {!one && <Legend names={series.map((s) => s.name)} />}
      <div className="relative" style={{ height: HEIGHT }}>
        {width > 0 && (
          <svg width={width} height={HEIGHT} role="img" tabIndex={0} className="type-small block touch-pan-y fill-muted-foreground"
            aria-label={`${title || series.map((s) => s.name).join(" and ")}, ${dates[0].label} to ${dates[n - 1].label}. Use the left and right arrow keys to read each date.`}
            onPointerMove={(e) => {
              const px = e.clientX - e.currentTarget.getBoundingClientRect().left;
              setAt(dates.reduce((best, _, i) => (Math.abs(x(i) - px) < Math.abs(x(best) - px) ? i : best), 0));
            }}
            onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
            onKeyDown={(e) => { const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (by) { e.preventDefault(); move(by); } }}>
            {ticks.map((v) => <g key={v}><line x1={LEFT} x2={width - right} y1={y(v)} y2={y(v)} className="stroke-border" /><text x={LEFT - 10} y={y(v) + 4} textAnchor="end">{tick(v)}</text></g>)}
            {dates.map((d, i) => (n - 1 - i) % every === 0 && (stacked || i === 0 || x(i) - LEFT > 30) && <text key={d.time} x={x(i)} y={HEIGHT - 8} textAnchor="middle">{d.label}</text>)}
            {stacked ? dates.map((d, i) => series.map((s, k) => {
              const from = y(below(k, i)), height = from - y(below(k + 1, i));
              return height > 0 && <rect key={`${d.time} ${s.name}`} x={x(i) - bar / 2} width={bar} y={from - height} height={Math.max(1, height - (k ? 2 : 0))}
                className={cn(FILL[k], at !== null && at !== i && "opacity-40")} />;
            })) : (
              <>
                {at !== null && <line x1={x(at)} x2={x(at)} y1={TOP} y2={y(0)} className="stroke-input" />}
                {one && series[0].values.every(Boolean) && <>
                  <defs><linearGradient id={id} x1="0" x2="0" y1="0" y2="1"><stop stopColor="var(--chart-1)" stopOpacity=".22" /><stop offset="1" stopColor="var(--chart-1)" stopOpacity="0" /></linearGradient></defs>
                  <path d={`${path(0)}V${y(0)}H${x(0)}Z`} fill={`url(#${id})`} className="drawn" />
                </>}
                {series.map((s, k) => <path key={s.name} d={path(k)} fill="none" strokeWidth={2.5} strokeLinejoin="round" strokeLinecap="round" className={cn("drawn", stroke[k])} />)}
                {series.map((s, k) => { const i = at ?? n - 1, v = s.values[i]; return v && <circle key={s.name} cx={x(i)} cy={y(v.value)} r={5} strokeWidth={2} className={cn("stroke-background", fill[k])} />; })}
                {end && at === null && <text x={x(n - 1) + 12} y={y(end.value) + 5} className="type-ui fill-foreground text-[15px] font-semibold">{end.text}</text>}
              </>
            )}
          </svg>
        )}
        {at !== null && (
          <div role="status" className={cn("type-small pointer-events-none absolute top-0 z-10 rounded-md border bg-popover px-3 py-2 whitespace-nowrap text-popover-foreground shadow-raised", x(at) > width / 2 && "-translate-x-full")}
            style={{ left: x(at) + (x(at) > width / 2 ? -14 : 14) }}>
            <b className="type-ui block font-semibold">{dates[at].label}</b>
            {one ? series[0].values[at]?.text ?? "No data" : <Legend stacked names={series.map((s) => s.name)} values={series.map((s) => s.values[at]?.text ?? "No data")} />}
          </div>
        )}
      </div>
    </div>
  );
}
