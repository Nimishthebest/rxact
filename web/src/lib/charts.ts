import type { Part } from "@/lib/api";

// Which charts fit a result, decided by its shape alone: no AI, so the same result always gets the same chart.
// Raw values only set positions and lengths; every number shown is the text the server formatted.

export interface Value { value: number; text: string }
/** One line or stack layer per series; null = no row for that date. */
export interface TimeData { title: string; percent: boolean; dates: { time: number; label: string }[]; series: { name: string; values: (Value | null)[] }[] }
export interface GroupData { title: string; series: string[]; groups: { name: string; bars: (Value | null)[] }[] }
export interface DonutData { title: string; slices: (Value & { name: string })[] }
export type View = { kind: "line" | "stacked"; data: TimeData } | { kind: "grouped"; data: GroupData } | { kind: "donut"; data: DonutData } | { kind: "table" };

const MAX_SERIES = 6, MAX_GROUPS = 12, MAX_SLICES = 5, MAX_STACKS = 26;
const TABLE: View = { kind: "table" };

/** True when the parts add up to a whole: plain sums over every row. Shares, averages and distinct counts don't
 *  (a prescriber can be in two groups), and a top 5 leaves the rest out. When in doubt, false. */
const addsUp = (part: Part) => part.source === "semantic" && /\bSUM\(/i.test(part.sql) && !/\/|\bDISTINCT\b|\b(AVG|MIN|MAX|MEDIAN)\(|\bLIMIT\b|\bHAVING\b/i.test(part.sql);

/** The measures worth drawing. Uneven periods come with a "per week" column: it replaces the total, which would show
 *  a rise for every five-week month. Changes sit beside the values they compare, so they stay in the table. */
function measuresOf({ headers }: Part) {
  const all = headers.flatMap((h, i) => (h.measure && !/, (% )?change$/.test(h.label) ? [i] : []));
  const perWeek = all.filter((i) => headers[i].label.endsWith(", per week"));
  return perWeek.length ? perWeek : all;
}

/** Every chart that fits, best first. The table always fits. */
export function viewsOf(part: Part): View[] {
  const { headers, rows, cells } = part, measures = measuresOf(part);
  const dims = headers.flatMap((h, i) => (h.measure ? [] : [i])), dates = dims.filter((i) => headers[i].kind === "date"), texts = dims.filter((i) => headers[i].kind !== "date");
  if (rows.length < 2 || part.truncated || !measures.length || measures.length > 4 || dates.length > 1) return [TABLE];

  const kind = headers[measures[0]].kind;
  const value = (r: number, m: number): Value | null => (rows[r][m] === null ? null : { value: Number(rows[r][m]), text: cells[r][m] });
  const highest = measures.map((m) => Math.max(...rows.map((r) => Number(r[m] ?? 0)))), top = Math.max(...highest);
  const drawable = measures.every((m) => headers[m].kind === kind && rows.every((r) => Number(r[m] ?? 0) >= 0));       // NaN fails too
  if (!drawable || top <= 0 || highest.some((h) => h < top / 20)) return [TABLE];      // scales too far apart to share an axis

  const single = measures.length === 1, title = single ? headers[measures[0]].label : "", percent = kind === "percent";
  const unique = (columns: number[]) => new Set(rows.map((r) => JSON.stringify(columns.map((c) => r[c])))).size === rows.length;
  const distinct = (c: number) => [...new Set(cells.map((r) => r[c]))];
  if (!unique(dims)) return [TABLE];
  const rowAt = new Map(rows.map((_, r) => [JSON.stringify(dims.map((c) => cells[r][c])), r]));
  const cross = (a: number, b: number) => (x: string, y: string) => {
    const r = rowAt.get(JSON.stringify(dims.map((c) => (c === a ? x : c === b ? y : ""))));
    return r === undefined ? null : value(r, measures[0]);
  };

  if (dates.length) {
    const [d] = dates, times = new Map(rows.map((r, i) => [Date.parse(String(r[d])), cells[i][d]]));
    if ([...times.keys()].some(Number.isNaN)) return [TABLE];
    const axis = [...times].sort((a, b) => a[0] - b[0]).map(([time, label]) => ({ time, label }));
    if (!texts.length) {
      if (axis.length < 3) return [TABLE];
      const order = rows.map((_, r) => r).sort((a, b) => Date.parse(String(rows[a][d])) - Date.parse(String(rows[b][d])));
      return [{ kind: "line", data: { title, percent, dates: axis, series: measures.map((m) => ({ name: headers[m].label, values: order.map((r) => value(r, m)) })) } }, TABLE];
    }
    const names = distinct(texts[0]);
    if (texts.length > 1 || !single) return [TABLE];
    const at = cross(texts[0], d);
    if (axis.length === 2 && names.length > 1 && names.length <= MAX_GROUPS) {
      return [{ kind: "grouped", data: { title, series: axis.map((x) => x.label), groups: names.map((name) => ({ name, bars: axis.map((x) => at(name, x.label)) })) } }, TABLE];
    }
    if (axis.length < 3 || names.length > MAX_SERIES) return [TABLE];
    const data = { title, percent, dates: axis, series: names.map((name) => ({ name, values: axis.map((x) => at(name, x.label)) })) };
    return [{ kind: "line", data }, ...(names.length > 1 && addsUp(part) && axis.length <= MAX_STACKS ? [{ kind: "stacked", data } as const] : []), TABLE];
  }

  if (texts.length === 1) {
    const [t] = texts, names = distinct(t);
    if (names.length !== rows.length) return [TABLE];
    if (single) {      // the table already draws a bar beside each number
      const slices = rows.map((_, r) => ({ name: cells[r][t], value: 0, text: "", ...value(r, measures[0]) }));
      return [TABLE, ...(addsUp(part) && rows.length <= MAX_SLICES && slices.every((s) => s.value > 0) ? [{ kind: "donut", data: { title, slices } } as const] : [])];
    }
    if (rows.length > MAX_GROUPS) return [TABLE];
    return [{ kind: "grouped", data: { title, series: measures.map((m) => headers[m].label), groups: rows.map((_, r) => ({ name: cells[r][t], bars: measures.map((m) => value(r, m)) })) } }, TABLE];
  }

  if (texts.length === 2 && single) {
    const [a, b] = distinct(texts[1]).length <= MAX_SERIES ? texts : [texts[1], texts[0]];
    const groups = distinct(a), series = distinct(b), at = cross(a, b);
    if (groups.length < 2 || groups.length > MAX_GROUPS || series.length < 2 || series.length > MAX_SERIES) return [TABLE];
    return [{ kind: "grouped", data: { title, series, groups: groups.map((name) => ({ name, bars: series.map((s) => at(name, s)) })) } }, TABLE];
  }
  return [TABLE];
}
