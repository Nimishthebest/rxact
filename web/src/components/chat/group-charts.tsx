import { BG, FILL, Legend } from "@/components/chat/series";
import type { DonutData, GroupData } from "@/lib/charts";
import { cn } from "@/lib/utils";

/** A few numbers per group, side by side. Every bar carries its value, so there is nothing to hover for. */
export function GroupedBars({ data: { title, series, groups } }: { data: GroupData }) {
  const max = Math.max(...groups.flatMap((g) => g.bars.map((b) => b?.value ?? 0)));
  return (
    <div>
      {title && <p className="type-ui mb-2 font-semibold">{title}</p>}
      <Legend names={series} />
      <ul className="type-ui divide-y border-t font-normal">
        {groups.map((g, row) => (
          <li key={g.name} className="grid items-center gap-x-4 gap-y-1 py-2.5 sm:grid-cols-[160px_1fr]">
            <span className="wrap-anywhere">{g.name}</span>
            <ul className="grid gap-0.5">{g.bars.map((b, i) => (
              <li key={series[i]} className="flex items-center gap-2">
                <span className="sr-only">{series[i]}</span>
                {b ? <><span className="flex min-w-0 flex-1"><i aria-hidden="true" className={cn("bar h-4 min-w-0.5 rounded-r-[5px]", BG[i])} style={{ width: `${(100 * b.value) / max}%`, animationDelay: `${0.25 + Math.min(row, 12) * 0.07 + i * 0.05}s` }} /></span><span className="type-small min-w-14 text-right">{b.text}</span></>
                  : <span className="type-small text-muted-foreground">No data</span>}
              </li>
            ))}</ul>
          </li>
        ))}
      </ul>
    </div>
  );
}

const SIZE = 200, OUTER = 98, INNER = 60;

/** Parts of one whole, five at most. The legend gives each value and its share of the total. */
export function Donut({ data: { title, slices } }: { data: DonutData }) {
  const total = slices.reduce((sum, s) => sum + s.value, 0);
  const point = (part: number, r: number) => { const a = 2 * Math.PI * part - Math.PI / 2; return `${SIZE / 2 + r * Math.cos(a)} ${SIZE / 2 + r * Math.sin(a)}`; };
  const starts = slices.map((_, i) => slices.slice(0, i).reduce((sum, s) => sum + s.value, 0) / total);
  return (
    <div>
      <p className="type-ui mb-4 font-semibold">{title}</p>
      <div className="flex flex-wrap items-center gap-x-10 gap-y-5">
        <svg width={SIZE} height={SIZE} aria-hidden="true" className="shrink-0">
          {slices.map((s, i) => {
            const from = starts[i], to = Math.min(from + s.value / total, from + 0.9999), large = to - from > 0.5 ? 1 : 0;
            return <path key={s.name} className={cn("stroke-background", FILL[i])} strokeWidth={2}
              d={`M${point(from, OUTER)}A${OUTER} ${OUTER} 0 ${large} 1 ${point(to, OUTER)}L${point(to, INNER)}A${INNER} ${INNER} 0 ${large} 0 ${point(from, INNER)}Z`} />;
          })}
        </svg>
        <table className="type-ui min-w-[240px] flex-1 font-normal">
          <thead className="sr-only"><tr><th scope="col">Group</th><th scope="col">{title}</th><th scope="col">Share of the total</th></tr></thead>
          <tbody>{slices.map((s, i) => (
            <tr key={s.name} className="border-b last:border-b-0">
              <td className="py-2"><span className="flex items-center gap-2"><i aria-hidden="true" className={cn("size-2.5 shrink-0 rounded-[3px]", BG[i])} />{s.name}</span></td>
              <td className="py-2 pl-4 text-right">{s.text}</td>
              <td className="py-2 pl-4 text-right font-semibold">{((100 * s.value) / total).toFixed(1)}%</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </div>
  );
}
