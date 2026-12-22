// npm test. Which charts a result may be shown as: a wrong chart is worse than none.
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Part } from "./api.ts";
import { viewsOf } from "./charts.ts";

const SUM = 'SELECT "region", SUM("trx") FROM t GROUP BY 1';
const SHARE = 'SELECT "a" * 1.0 / NULLIF("b", 0) FROM t';
const MONTHS = ["2026-01-01", "2026-02-01", "2026-03-01"];

/** columns: "date:Month", "text:Region", "number:TRx" (number and percent are measures). */
function part(columns: string[], rows: (string | number | null)[][], sql = SUM, extra: Partial<Part> = {}): Part {
  const headers = columns.map((c) => { const [kind, label] = c.split(":"); return { kind, label, measure: kind === "number" || kind === "percent" }; });
  return { question: "", role: "main", purpose: null, source: "semantic", assumptions: [], explain: [], sql, headers, rows, cells: rows.map((r) => r.map((v) => (v === null ? "-" : String(v)))), total_rows: rows.length, truncated: false, ...extra };
}
const kinds = (p: Part) => viewsOf(p).map((v) => v.kind).join(" ");
const regions = (sql: string, extra?: Partial<Part>) => part(["text:Region", "number:TRx"], [["West", 30], ["East", 20]], sql, extra);
const monthly = (groups: string[], sql = SUM) => part(["date:Month", "text:Brand", "number:TRx"], MONTHS.flatMap((m) => groups.map((g, i) => [m, g, 10 + i])), sql);

test("a donut needs parts that add up to a whole", () => {
  assert.equal(kinds(regions(SUM)), "table donut");
  assert.equal(kinds(regions(SHARE)), "table");                                          // a share per region
  assert.equal(kinds(regions('SELECT COUNT(DISTINCT "hcp_id") FROM t')), "table");       // one prescriber can be in two groups
  assert.equal(kinds(regions(`${SUM} LIMIT 2`)), "table");                               // a top 2 leaves the rest out
  assert.equal(kinds(regions(SUM, { source: "fallback" })), "table");
  assert.equal(kinds(part(["text:Region", "number:TRx"], [1, 2, 3, 4, 5, 6].map((n) => [`R${n}`, n]))), "table");
});

test("one or more groups over time", () => {
  assert.equal(kinds(part(["date:Month", "number:TRx"], MONTHS.map((m, i) => [m, i + 1]))), "line table");
  assert.equal(kinds(monthly(["A", "B"])), "line stacked table");
  assert.equal(kinds(monthly(["A", "B"], SHARE)), "line table");
  assert.equal(kinds(monthly(["A", "B", "C", "D", "E", "F", "G"])), "table");            // too many lines to tell apart
});

test("dates are put in order and a missing one stays empty", () => {
  const [view] = viewsOf(part(["date:Month", "text:Brand", "number:TRx"], [["2026-03-01", "A", 3], ["2026-01-01", "A", 1], ["2026-02-01", "A", 2], ["2026-01-01", "B", 9]]));
  assert.ok(view.kind === "line");
  assert.deepEqual(view.data.series.map((s) => s.values.map((v) => v?.value ?? null)), [[1, 2, 3], [9, null, null]]);
});

test("uneven months use the per-week figure, not the total", () => {
  const [view] = viewsOf(part(["date:Month", "number:TRx", "number:TRx, per week"], MONTHS.map((m, i) => [m, [50, 40, 40][i], 10])));
  assert.ok(view.kind === "line");
  assert.equal(view.data.title, "TRx, per week");
  assert.deepEqual(view.data.series[0].values.map((v) => v?.value), [10, 10, 10]);
});

test("measures share an axis only when they are alike", () => {
  const two = (a: string, b: string, scale: number) => kinds(part(["text:Region", a, b], [["West", 30, 30 * scale], ["East", 20, 20 * scale]]));
  assert.equal(two("number:TRx", "number:NRx", 0.4), "grouped table");
  assert.equal(two("number:TRx", "number:Calls", 0.01), "table");
  assert.equal(two("number:TRx", "percent:Share", 0.4), "table");
});

test("two periods side by side, without the change columns", () => {
  const [view] = viewsOf(part(["text:Region", "number:TRx", "number:TRx, previous", "number:TRx, change", "number:TRx, % change"], [["West", 30, 40, -10, -0.25], ["East", 20, 10, 10, 1]]));
  assert.ok(view.kind === "grouped");
  assert.deepEqual(view.data.series, ["TRx", "TRx, previous"]);
  assert.equal(kinds(part(["date:Quarter", "text:Region", "number:TRx"], MONTHS.slice(1).flatMap((m) => [[m, "West", 1], [m, "East", 2]]))), "grouped table");
});

test("negative, cut off or repeated rows are never drawn", () => {
  assert.equal(kinds(part(["date:Month", "number:Growth"], MONTHS.map((m, i) => [m, i - 1]))), "table");
  assert.equal(kinds(part(["date:Month", "number:TRx"], MONTHS.map((m) => [m, 1]), SUM, { truncated: true })), "table");
  assert.equal(kinds(part(["date:Month", "number:TRx"], [...MONTHS, MONTHS[0]].map((m) => [m, 1]))), "table");
});
