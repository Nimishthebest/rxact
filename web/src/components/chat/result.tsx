import { useMemo, useState } from "react";
import { ChartBar, ChartColumnStacked, ChartLine, ChartPie, Table2 } from "lucide-react";
import { Donut, GroupedBars } from "@/components/chat/group-charts";
import { TimeChart } from "@/components/chat/time-chart";
import { Button } from "@/components/ui/button";
import type { Part } from "@/lib/api";
import { viewsOf } from "@/lib/charts";
import { cn } from "@/lib/utils";

const FIRST_ROWS = 10;        // rows shown before "Show all"

/** One value that the sentence already gives needs no table. */
export const worthShowing = (part: Part) => part.rows.length > 1 || (part.rows.length === 1 && part.headers.filter((h) => h.measure).length > 1);

export function CopyButton({ text, children }: { text: string; children: string }) {
  const [said, setSaid] = useState("");
  async function copy() {
    try { await navigator.clipboard.writeText(text); setSaid("Copied"); } catch { setSaid("Couldn’t copy"); }
    setTimeout(() => setSaid(""), 1500);
  }
  return <Button variant="ghost" onClick={copy}>{said || children}</Button>;
}

const VIEWS = {
  line: { label: "Line", Icon: ChartLine }, stacked: { label: "Stacked", Icon: ChartColumnStacked }, grouped: { label: "Bars", Icon: ChartBar },
  donut: { label: "Donut", Icon: ChartPie }, table: { label: "Table", Icon: Table2 },
};

/** Numbers appear exactly as the server formatted them; raw values only set bar lengths and chart heights. */
export function Result({ part }: { part: Part }) {
  const views = useMemo(() => viewsOf(part), [part]);
  const [picked, setPicked] = useState(0);
  const [all, setAll] = useState(false);
  const view = views[picked] ?? views[0], view0 = views[0].kind, rest = part.cells.length - FIRST_ROWS;
  const copy = <CopyButton text={[part.headers.map((h) => h.label), ...part.cells].map((r) => r.join("\t")).join("\n")}>Copy table</CopyButton>;
  return (
    <div className="grid gap-5 rounded-lg border bg-card p-4 *:min-w-0 sm:p-6">
      {views.length > 1 && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div role="group" aria-label="Show as" className="flex w-fit flex-wrap rounded-pill bg-muted p-1">
            {views.map(({ kind }, i) => {
              const { label, Icon } = VIEWS[kind === "table" && view0 === "table" ? "grouped" : kind];      // first choice: that table has bars in it
              return <button key={kind} type="button" aria-pressed={view.kind === kind} onClick={() => setPicked(i)}
                className={cn("type-ui flex min-h-9 items-center gap-2 rounded-pill px-4 text-muted-foreground transition-colors", view.kind === kind ? "bg-background font-semibold text-foreground shadow-sm" : "hover:text-foreground")}>
                <Icon className="size-4" aria-hidden="true" />{label}</button>;
            })}
          </div>
          {copy}
        </div>
      )}
      {view.kind === "line" || view.kind === "stacked" ? <TimeChart key={view.kind} data={view.data} stacked={view.kind === "stacked"} />
        : view.kind === "grouped" ? <GroupedBars data={view.data} />
        : view.kind === "donut" ? <Donut data={view.data} />
        : <Table part={part} rows={all ? part.cells.length : FIRST_ROWS} />}
      {(views.length < 2 || (view.kind === "table" && !all && rest > 0)) && <div className="-mx-4 -mt-2 -mb-1 flex flex-wrap justify-between">
        {view.kind === "table" && !all && rest > 0 ? <Button variant="ghost" onClick={() => setAll(true)}>
        {part.truncated ? `Show the first ${part.cells.length} of ${part.total_rows.toLocaleString("en-US")} rows` : `Show all ${part.cells.length} rows`}</Button> : <span />}
        {views.length < 2 && copy}
      </div>}
    </div>
  );
}

/** A bar beside each number, only when one measure is shown and it can't be negative. */
function barScale(part: Part) {
  const measures = part.headers.flatMap((h, i) => (h.measure ? [i] : []));
  if (measures.length !== 1 || part.rows.length < 2) return null;
  const values = part.rows.map((r) => Number(r[measures[0]] ?? 0)), max = Math.max(...values);
  return max > 0 && Math.min(...values) >= 0 ? { column: measures[0], width: (r: number) => `${(100 * values[r]) / max}%` } : null;
}

function Table({ part, rows }: { part: Part; rows: number }) {
  const bars = barScale(part);
  const number = part.headers.map((h) => h.kind === "number" || h.kind === "percent");
  return (
    <div tabIndex={0} role="group" aria-label="Result table" className="overflow-x-auto">
      <table className="type-ui w-full font-normal">
        <thead><tr>{part.headers.map((h, c) => <th key={c} scope="col" className={cn("border-b border-input px-3 py-2 text-left font-semibold first:pl-0 last:pr-0", number[c] && "text-right")}>{h.label}</th>)}</tr></thead>
        <tbody>{part.cells.slice(0, rows).map((cells, r) => (
          <tr key={r} className="last:*:border-b-0">{cells.map((text, c) => (
            <td key={c} className={cn("border-b px-3 py-3 first:pl-0 last:pr-0", number[c] && "text-right whitespace-nowrap", part.headers[c].kind === "date" && "whitespace-nowrap", bars?.column === c && "w-1/2")}>
              {bars?.column === c ? (
                <span className="flex items-center justify-end gap-3">
                  <span aria-hidden="true" className="h-5 min-w-12 flex-1"><span className="bar block h-full rounded-r-[6px] bg-chart-1" style={{ width: bars.width(r), animationDelay: `${0.25 + Math.min(r, 12) * 0.07}s` }} /></span>
                  <b className="min-w-14 text-[15px]">{text}</b>
                </span>
              ) : text}
            </td>
          ))}</tr>
        ))}</tbody>
      </table>
    </div>
  );
}
