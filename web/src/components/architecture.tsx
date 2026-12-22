import { cn } from "@/lib/utils";

// The path of a question through the system (src/pharmasql/assistant.py), drawn twice: across for wide screens, down for phones.
const LOOK = {
  you: { box: "fill-foreground", text: "fill-background", name: "You" },
  ai: { box: "fill-coral", text: "fill-coral-foreground", name: "AI" },
  code: { box: "fill-background stroke-input", text: "fill-foreground", name: "Code" },
};
const NODES = {
  ask: ["you", "You ask", "In plain English"],
  layer: ["you", "Semantic layer", "Metrics you approved"],
  read: ["ai", "Reads it", "Claude Haiku"],
  compile: ["code", "Builds the SQL", "Compiler, sqlglot"],
  write: ["ai", "Writes the SQL", "Claude Sonnet"],
  check: ["code", "Checks the SQL", "Read-only, sqlglot"],
  run: ["code", "Runs the SQL", "DuckDB"],
  files: ["you", "Your files", "Excel and CSV"],
  answer: ["ai", "Writes the answer", "Claude Haiku"],
} as const;

interface Layout {
  top: number; width: number; height: number; box: number;
  at: Record<keyof typeof NODES, [number, number]>;              // top left corner of each box
  arrows: string[]; labels: [number, number, string, ("start" | "middle" | "end")?][];
}
const TALL = 64;

const ACROSS: Layout = {
  top: -27, width: 1160, height: 399, box: 152,
  at: { ask: [1, 154], read: [193, 154], layer: [289, -26], compile: [443, 84], write: [443, 224], check: [635, 154], run: [825, 154], files: [825, 307], answer: [1007, 154] },
  arrows: ["M153 186H189", "M345 176H394V116H439", "M345 196H394V256H439", "M329 38V150", "M419 38V61H519V80", "M595 116H615V176H631", "M595 256H615V196H631", "M787 186H821", "M901 307V222", "M977 186H1003"],
  labels: [[388, 146, "covered", "end"], [388, 234, "not covered", "end"], [318, 98, "names", "end"], [530, 66, "formulas"], [912, 268, "loaded once"]],
};
const DOWN: Layout = {
  top: 0, width: 340, height: 634, box: 152,
  at: { ask: [187, 1], layer: [1, 105], read: [187, 105], compile: [1, 229], write: [187, 229], check: [187, 341], files: [1, 453], run: [187, 453], answer: [187, 565] },
  arrows: ["M263 65V101", "M153 137H183", "M28 169V225", "M220 169V198H110V225", "M290 169V225", "M77 293V373H183", "M263 293V337", "M263 405V449", "M153 485H183", "M263 517V561"],
  labels: [[165, 192, "covered", "middle"], [284, 214, "not covered", "end"], [36, 202, "formulas"]],
};

function Drawing({ layout: { top, width, height, box, at, arrows, labels }, id, className }: { layout: Layout; id: string; className: string }) {
  return (
    <svg viewBox={`0 ${top} ${width} ${height}`} aria-hidden="true" className={cn("h-auto w-full", className)}>
      <defs><marker id={id} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0L8 4L0 8Z" className="fill-muted-foreground" /></marker></defs>
      {arrows.map((d) => <path key={d} d={d} fill="none" strokeWidth={1.5} strokeLinejoin="round" className="stroke-muted-foreground" markerEnd={`url(#${id})`} />)}
      {labels.map(([x, y, text, anchor]) => <text key={text} x={x} y={y} textAnchor={anchor} className="fill-muted-foreground text-[13px]">{text}</text>)}
      {(Object.keys(NODES) as (keyof typeof NODES)[]).map((key) => {
        const [who, title, detail] = NODES[key], [x, y] = at[key], look = LOOK[who];
        return (
          <g key={key}>
            <rect x={x} y={y} width={box} height={TALL} rx={14} className={look.box} />
            <text x={x + box / 2} y={y + 28} textAnchor="middle" className={cn("text-[15px] font-[650]", look.text)}>{title}</text>
            <text x={x + box / 2} y={y + 47} textAnchor="middle" className={cn("text-[13px]", look.text)}>{detail}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function Architecture() {
  return (
    <figure className="mt-12">
      <p className="sr-only">You ask in plain English. Claude Haiku reads the question using the names in the semantic layer, the metrics you approved. If a metric covers it, the compiler builds the SQL from its formula with sqlglot. If none does, Claude Sonnet writes the SQL. Either way the SQL is checked to be read-only, then DuckDB runs it on your files, and Claude Haiku writes the answer from the result.</p>
      <Drawing layout={ACROSS} id="across" className="max-lg:hidden" />
      <Drawing layout={DOWN} id="down" className="mx-auto max-w-[400px] lg:hidden" />
      <figcaption className="type-ui mt-8 flex flex-wrap items-center gap-x-6 gap-y-2 font-normal text-muted-foreground">
        {Object.values(LOOK).map(({ name, box }) => <span key={name} className="flex items-center gap-2"><svg width="16" height="16" aria-hidden="true"><rect x="1" y="1" width="14" height="14" rx="4" className={box} /></svg>{name}</span>)}
        <span>If your data can’t answer the question, it says so or asks what you meant.</span>
      </figcaption>
    </figure>
  );
}
