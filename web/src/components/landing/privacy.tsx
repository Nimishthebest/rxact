import { useState } from "react";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { useSeen } from "@/lib/motion";
import { cn } from "@/lib/utils";

// What leaves the computer: src/pharmasql/uploads.py and llm/*. Keep this true when a prompt changes.
const MOMENTS: { name: string; out: string[]; back: string; note: string }[] = [
  { name: "Your files load", out: [], back: "", note: "They go into a database on your own computer. Drafting starts after that." },
  { name: "Metrics are drafted", out: ["Table and column names", "Value ranges and common values", "The notes and answers you type"], back: "Draft definitions", note: "Whole rows are never sent at this step." },
  { name: "You ask a question", out: ["Your question and earlier ones", "Definitions and column names", "Common values in your data", "The result of the query"], back: "The answer in words", note: "When no metric fits, Claude also writes the SQL. It still runs on your computer." },
];
const STAYS = ["Your Excel and CSV files", "The database", "Every calculation"];

/** The logo's capsule pulled apart: your computer on the left, Claude on the right, and only what crosses in between. */
export function Privacy() {
  const [at, setAt] = useState(2);
  const [ref, seen] = useSeen<HTMLDivElement>();
  const { out, back, note } = MOMENTS[at];
  return (
    <div ref={ref} className="mt-10">
      <div role="group" aria-label="When" className="inline-grid grid-cols-3 gap-1 rounded-lg border bg-background p-1 max-sm:grid">
        {MOMENTS.map(({ name }, i) => (
          <button key={name} type="button" aria-pressed={i === at} onClick={() => setAt(i)}
            className={cn("type-ui min-h-11 rounded-md px-3 py-1.5 transition-colors sm:px-5", i === at ? "bg-primary font-semibold text-primary-foreground" : "hover:bg-accent")}>{name}</button>
        ))}
      </div>

      <div className="mt-8 grid items-stretch lg:h-[400px] lg:grid-cols-[minmax(0,1fr)_340px_minmax(0,0.72fr)] xl:grid-cols-[minmax(0,1fr)_440px_minmax(0,0.62fr)]">
        <section className="relative grid content-center gap-5 rounded-t-[56px] bg-capsule px-8 py-10 text-white sm:px-12 lg:rounded-l-[200px] lg:rounded-tr-none lg:pl-24">
          <h3 className="type-title max-sm:text-[30px]">Your computer</h3>
          <ul className="type-lead grid gap-2">{STAYS.map((x) => <li key={x}>{x}</li>)}</ul>
          <p className="type-ui font-normal text-white/80">Whole files are never sent.</p>
          <Edge className="left-full fill-capsule" />
        </section>

        <div aria-live="polite" className="grid content-center gap-4 px-2 py-8 lg:px-0">
          {out.length === 0 && <p key="none" className="type-heading px-8 text-center motion-safe:animate-rise">Nothing leaves</p>}
          {seen && out.map((what, i) => <Crossing key={`${at}${what}`} text={what} order={i} />)}
          {seen && back && <Crossing key={`${at}${back}`} text={back} order={out.length + 1} back />}
        </div>

        <section className={cn("relative grid content-center gap-3 rounded-b-[56px] bg-coral px-8 py-10 text-coral-foreground transition-opacity duration-500 sm:px-12 lg:rounded-r-[200px] lg:rounded-bl-none", !out.length && "opacity-35")}>
          <Edge className="right-full -scale-x-100 fill-coral" />
          <h3 className="type-title max-sm:text-[30px]">Claude</h3>
          <p className="type-body max-w-[15em]">Sees only what is listed here, and never your files.</p>
        </section>
      </div>
      <p className="type-body mt-6 text-center text-muted-foreground">{note}</p>
    </div>
  );
}

/** The half's flat edge coming apart into dots. */
const Edge = ({ className }: { className: string }) => (
  <svg viewBox="0 0 60 400" preserveAspectRatio="none" aria-hidden="true" className={cn("absolute inset-y-0 h-full w-[60px] max-lg:hidden", className)}>
    {Array.from({ length: 5 }, (_, i) => Array.from({ length: 34 }, (_, j) => <circle key={`${i} ${j}`} cx={i * 12 + (j % 2 ? 0 : 6)} cy={j * 12 + 2} r={7.4 - i * 1.45} />))}
  </svg>
);

/** One thing on its way across. On phones the halves are above each other, so it simply rises into place. */
function Crossing({ text, order, back }: { text: string; order: number; back?: boolean }) {
  const Arrow = back ? ArrowLeft : ArrowRight;
  return (
    <p style={{ animationDelay: `${order * 160}ms` }}
      className={cn("type-ui relative z-1 grid gap-1.5 text-center font-semibold", back ? "text-foreground motion-safe:animate-back" : "motion-safe:animate-across")}>
      <span className="sr-only">{back ? "Comes back:" : "Sent:"}</span>
      <span className="flex items-center justify-center gap-2"><Arrow className="size-4 shrink-0 lg:hidden rotate-90" aria-hidden="true" />{text}</span>
      <svg aria-hidden="true" className={cn("h-2 w-full overflow-visible max-lg:hidden", back && "-scale-x-100")}><line x1="4" x2="100%" y1="4" y2="4" strokeWidth="6" className={cn("stream", back ? "stroke-coral" : "stroke-berry")} /></svg>
    </p>
  );
}
