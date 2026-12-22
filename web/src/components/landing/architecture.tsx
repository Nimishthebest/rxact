import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

// The path of a question through the system (src/pharmasql/assistant.py), in the drawing's own units.
type Who = "ai" | "code" | "you" | "layer" | "optional";
interface Box { who: Who; tag: string; title: string; text: string[]; at: [x: number, y: number, w: number, h: number] }

const W = 1600, H = 1812;
const SETUP = ["files", "tables", "draft", "approve"];
const BOXES: Record<string, Box> = {
  files: { who: "you", tag: "You", title: "Pharma files", text: ["Prescriptions, doctors,", "payers, rep calls"], at: [40, 72, 344, 168] },
  tables: { who: "code", tag: "Code, DuckDB", title: "Reads the tables", text: ["Column types, keys", "and likely joins"], at: [432, 72, 344, 168] },
  draft: { who: "ai", tag: "AI, Claude Sonnet", title: "Drafts definitions", text: ["What TRx or market", "share means here"], at: [824, 72, 344, 168] },
  approve: { who: "you", tag: "You", title: "Correct and approve", text: ["Saved as the", "semantic layer"], at: [1216, 72, 344, 168] },
  ask: { who: "you", tag: "You", title: "Ask in plain English", text: [], at: [40, 350, 400, 172] },
  no: { who: "code", tag: "Code", title: "Asks back or says no", text: ["When data can’t answer it"], at: [40, 586, 400, 142] },
  read: { who: "ai", tag: "AI, Claude Haiku", title: "Reads the question", text: ["Picks metric, filters and dates from", "the approved list. Writes no SQL"], at: [560, 384, 520, 168] },
  route: { who: "code", tag: "Code, compiler rules", title: "Does a metric cover it?", text: ["Checks joins and names, then routes"], at: [560, 590, 520, 140] },
  compile: { who: "code", tag: "Code, sqlglot", title: "Compiler builds the SQL", text: ["Turns the approved formula, joins", "and filters into a query.", "Same reading in, same SQL out"], at: [40, 840, 460, 218] },
  layer: { who: "layer", tag: "Approved by you", title: "Semantic layer", text: ["TRx, NRx, NBRx, share,", "calls per doctor, regions,", "payers, joins, synonyms"], at: [620, 840, 360, 218] },
  write: { who: "ai", tag: "AI, Claude Sonnet", title: "Writes the SQL", text: ["For what no metric covers, such as", "formulary status over time.", "Lists every assumption it made"], at: [1100, 840, 460, 218] },
  check: { who: "code", tag: "Code, both paths go through the same checks", title: "", text: [], at: [40, 1150, 1520, 176] },
  result: { who: "code", tag: "Code", title: "Prepares the result", text: ["Formats every number, evens out short and long months,", "and picks the chart by rules"], at: [40, 1398, 720, 170] },
  analyst: { who: "optional", tag: "Optional AI, Claude Sonnet", title: "Analyst mode", text: ["Suggests up to two more questions.", "Never writes the numbers"], at: [1040, 1398, 480, 170] },
  answer: { who: "ai", tag: "AI, Claude Haiku", title: "Writes the insight", text: ["Told to use only these numbers", "and to say what was assumed"], at: [40, 1640, 480, 170] },
  get: { who: "you", tag: "You get", title: "An answer you can check", text: ["The insight in words, a chart and table, the SQL behind it,", "and a label showing whether the compiler or AI wrote that SQL"], at: [620, 1640, 940, 170] },
};
const CHECKS: [number, string, string, string][] = [
  [66, "Read-only check", "sqlglot allows exactly one", "query and no changes"], [570, "Locked database", "DuckDB can’t open files", "or reach the internet"],
  [1074, "Runs on your computer", "30 second limit, and a cap", "on how many rows return"]];
const LOOK: Record<Who, { box: string; title: string; text: string }> = {
  ai: { box: "fill-coral stroke-coral", title: "fill-coral-foreground", text: "fill-coral-foreground" },
  code: { box: "fill-capsule stroke-capsule", title: "fill-white", text: "fill-white/85" },
  you: { box: "fill-background stroke-foreground", title: "fill-foreground", text: "fill-muted-foreground" },
  layer: { box: "fill-accent stroke-primary", title: "fill-foreground", text: "fill-foreground" },
  optional: { box: "fill-background stroke-coral [stroke-dasharray:9_7]", title: "fill-foreground", text: "fill-muted-foreground" },
};
const ARROWS = ["M388 156H424", "M780 156H816", "M1172 156H1208", "M444 436H532", "M820 556V582", "M556 660H448", "M640 752V790H270V832", "M1000 752V790H1330V832",
  "M820 836V756", "M616 950H508", "M984 950H1092", "M270 1062V1142", "M1240 1062V1142", "M400 1330V1390", "M280 1572V1632", "M524 1725H612"];
const DASHED = ["M1470 1150V1066", "M764 1483H1032", "M1524 1483H1582V680H1108"];
const NOTES: [number, number, string, ("start" | "middle" | "end")?, string?][] = [
  [40, 46, "Once per dataset", "start", "fill-foreground text-[26px] font-bold"], [40, 326, "Every question", "start", "fill-foreground text-[26px] font-bold"],
  [566, 366, "Run three times, the majority wins"], [498, 646, "neither", "middle"],
  [290, 777, "yes: the compiler", "start", "fill-primary text-[22px] font-bold"], [1040, 777, "only if not: AI as backup", "start", "fill-foreground text-[22px] font-bold"],
  [832, 818, "names, values"], [560, 932, "formulas", "middle"], [1040, 932, "definitions", "middle"], [1456, 1116, "one retry", "end"],
  [898, 1440, "if switched on and", "middle"], [898, 1468, "code sees a need", "middle"], [1566, 626, "extra questions take the", "end"], [1566, 654, "same route as yours", "end"]];

type Point = [number, number];
const DOWN: Point[] = [[400, 1238], [400, 1483], [280, 1483], [280, 1725], [1090, 1725]];
const START: Point[] = [[240, 436], [820, 436], [820, 660]];
const QUESTIONS: { ask: string; lines: [string, string]; path: Point[] }[] = [
  { ask: "Glucavex share by region?", lines: ["“Glucavex market share", "by region in Q2 2026?”"], path: [...START, [640, 660], [640, 790], [270, 790], [270, 1238], ...DOWN] },
  { ask: "Which drugs were preferred most?", lines: ["“Which drugs had preferred", "status most in 2025?”"], path: [...START, [1000, 660], [1000, 790], [1330, 790], [1330, 950], [1240, 950], [1240, 1238], ...DOWN] },
  { ask: "What is the adherence rate?", lines: ["“What is the adherence", "rate for Glucavex?”"], path: [...START, [240, 660]] },
];
const TAIL = 10;                           // dots in the moving question

/** A path with its length at every corner, and how far along it each box is reached. */
function measure(path: Point[]) {
  const ends = [0], reach: Record<string, number> = {};
  for (let i = 1; i < path.length; i++) {
    const [a, b] = [path[i - 1], path[i]], long = Math.hypot(b[0] - a[0], b[1] - a[1]);
    for (let s = 0; s <= long; s += 8) {
      const x = a[0] + ((b[0] - a[0]) * s) / long, y = a[1] + ((b[1] - a[1]) * s) / long;
      for (const [key, { at: [l, t, w, h] }] of Object.entries(BOXES)) if (!(key in reach) && x >= l && x <= l + w && y >= t && y <= t + h) reach[key] = ends[i - 1] + s;
    }
    ends.push(ends[i - 1] + long);
  }
  reach.layer = reach.route;
  const point = (l: number): Point => {
    const i = Math.max(1, ends.findIndex((e) => e >= l)), [a, b] = [path[i - 1], path[i]], k = (l - ends[i - 1]) / (ends[i] - ends[i - 1]);
    return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
  };
  return { ends, reach, point, long: ends[ends.length - 1] };
}

/** The diagram. The chosen question moves down it as the page is scrolled, and each box lights up when it gets there. */
export function Architecture() {
  const [picked, setPicked] = useState(0);
  const svg = useRef<SVGSVGElement>(null), scroller = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = svg.current!, box = scroller.current!, { path } = QUESTIONS[picked], { ends, reach, point, long } = measure(path);
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches, trail = el.querySelector("[data-trail]")!;
    const dots = [...el.querySelectorAll("[data-dot]")], boxes = [...el.querySelectorAll<SVGGElement>("[data-box]")];
    let at = 0, frame = 0, last = 0;

    const show = (line: number) => {
      const upTo = still ? long : at, head = point(upTo);
      trail.setAttribute("d", "M" + [...path.filter((_, i) => !i || ends[i] < upTo), head].map((p) => p.join(" ")).join("L"));
      dots.forEach((dot, i) => {
        const [x, y] = point(Math.max(0, at - (TAIL - 1 - i) * 17));
        dot.setAttribute("cx", `${x}`); dot.setAttribute("cy", `${y}`);
        dot.setAttribute("visibility", !still && at > 0 && at < long ? "visible" : "hidden");
      });
      for (const g of boxes) {
        const key = g.dataset.box!, early = SETUP.indexOf(key);
        g.toggleAttribute("data-on", still ? early >= 0 || key in reach : early >= 0 ? line > 150 + early * 24 : key in reach && (at > 0 || line > path[0][1]) && at >= reach[key]);
      }
      return head[0];
    };
    /** How far the question should be when this height of the drawing is at the reading line. */
    const goal = (line: number) => {
      let far = 0;
      for (let i = 1; i < path.length; i++) {
        if (line >= path[i][1]) far = ends[i];
        else if (line > path[i - 1][1] && far === ends[i - 1]) far += line - path[i - 1][1];
      }
      return line < path[0][1] ? 0 : far;
    };
    const step = (now: number) => {
      const ms = Math.min(40, now - (last || now - 16)), r = el.getBoundingClientRect(), line = ((innerHeight * 0.62 - r.top) / r.height) * H, gap = goal(line) - at;
      last = now;
      at = Math.abs(gap) < 1 ? at + gap : at + Math.sign(gap) * Math.min(Math.abs(gap), Math.max(1.1 * ms, Math.abs(gap) * 0.09));
      const x = show(line);
      if (gap && box.scrollWidth > box.clientWidth + 4) box.scrollLeft = (x / W) * box.scrollWidth - box.clientWidth / 2;       // narrow screens follow it
      frame = Math.abs(gap) < 1 ? 0 : requestAnimationFrame(step);
    };
    const wake = () => { if (!frame && !still) { last = 0; frame = requestAnimationFrame(step); } };
    show(-1);
    wake();
    addEventListener("scroll", wake, { passive: true }); addEventListener("resize", wake);
    return () => { cancelAnimationFrame(frame); removeEventListener("scroll", wake); removeEventListener("resize", wake); };
  }, [picked]);

  const text = (x: number, y: number, words: string, className: string, anchor?: "start" | "middle" | "end") => <text key={`${x} ${y}`} x={x} y={y} textAnchor={anchor} className={className}>{words}</text>;
  return (
    <figure className="mt-8 md:mt-12">
      <div role="group" aria-label="Pick a question to follow" className="sticky top-0 z-1 -mx-4 flex gap-2 overflow-x-auto bg-sidebar px-4 py-3 [scrollbar-width:none] sm:mx-0 sm:px-0">
        {QUESTIONS.map(({ ask }, i) => (
          <button key={ask} type="button" aria-pressed={i === picked} onClick={() => setPicked(i)}
            className={cn("type-ui min-h-11 shrink-0 rounded-pill border px-5 font-semibold transition-colors duration-300", i === picked ? "border-capsule bg-capsule text-white" : "border-input bg-background hover:bg-accent")}>{ask}</button>
        ))}
      </div>
      <p className="sr-only">Once per dataset, you upload files, code reads the tables, Claude Sonnet drafts definitions, and you correct and approve them as the semantic layer. For every question, Claude Haiku reads it using the approved names, three times, and the majority wins. Code checks whether an approved metric covers it. If yes, the compiler builds the SQL from the approved formula. Only if not, Claude Sonnet writes the SQL. If the data can’t answer, the system asks back or says no. Either way the SQL passes the same read-only checks and DuckDB runs it on your computer. Code formats the numbers and picks the chart, and Claude Haiku writes the insight.</p>
      <div ref={scroller} className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <svg ref={svg} viewBox={`-2 -2 ${W + 4} ${H + 4}`} aria-hidden="true" className="flow h-auto w-full min-w-[900px]">
          <defs><marker id="tip" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5.5" markerHeight="5.5" orient="auto"><path d="M0 0L10 5L0 10Z" className="fill-muted-foreground" /></marker></defs>
          <rect width={W} height={268} rx={28} className="fill-accent/60" /><rect x={540} y={330} width={560} height={418} rx={28} className="fill-accent/60" />
          {[...ARROWS, ...DASHED].map((d) => <path key={d} d={d} fill="none" strokeWidth={3} strokeLinejoin="round" strokeDasharray={DASHED.includes(d) ? "9 7" : undefined} className="stroke-muted-foreground" markerEnd="url(#tip)" />)}
          <path data-trail="" fill="none" strokeWidth={9} strokeLinecap="round" strokeDasharray="0 17" className="stroke-coral" />
          {Array.from({ length: TAIL }, (_, i) => <circle key={i} data-dot="" r={4 + i * 1.2} visibility="hidden" className="fill-coral" />)}
          {Object.entries(BOXES).map(([key, { who, tag, title, text: lines, at: [x, y, w, h] }]) => {
            const look = LOOK[who];
            return (
              <g key={key} data-box={key}>
                <rect x={x} y={y} width={w} height={h} rx={24} strokeWidth={2.5} className={look.box} />
                {text(x + 26, y + 37, tag, cn("text-[20px] font-semibold", look.text))}
                {title && text(x + 26, y + 75, title, cn("text-[30px] font-bold", look.title))}
                {(key === "ask" ? QUESTIONS[picked].lines : lines).map((line, i) => text(x + 26, y + 109 + i * 30, line, cn("text-[22px]", look.text)))}
                {key === "check" && CHECKS.map(([left, head, one, two]) => <g key={head}>{text(left, 1229, head, cn("text-[30px] font-bold", look.title))}{text(left, 1262, one, cn("text-[22px]", look.text))}{text(left, 1290, two, cn("text-[22px]", look.text))}</g>)}
              </g>
            );
          })}
          {NOTES.map(([x, y, words, anchor, className]) => text(x, y, words, className ?? "fill-muted-foreground text-[20px] font-semibold", anchor))}
        </svg>
      </div>
    </figure>
  );
}
