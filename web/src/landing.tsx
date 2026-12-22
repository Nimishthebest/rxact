import type { ReactNode } from "react";
import { Architecture } from "@/components/architecture";
import { DitherCapsule } from "@/components/dither-capsule";
import { HowItWorks } from "@/components/how-it-works";
import { Mark } from "@/components/mark";
import { ThemeToggle } from "@/components/theme-toggle";
import { Upload } from "@/components/upload";
import { cn } from "@/lib/utils";

const WRAP = "mx-auto w-full max-w-[1240px] px-4 sm:px-8";
const TITLE = "type-title max-w-[17em] text-balance max-sm:text-[30px]";

function Split({ title, text, children }: { title: string; text: string[]; children: ReactNode }) {
  return (
    <div className={cn(WRAP, "grid items-center gap-8 py-16 md:grid-cols-2 md:gap-16 md:py-24")}>
      <div className="grid gap-4"><h2 className={TITLE}>{title}</h2>{text.map((t) => <p key={t} className="type-body max-w-[34em]">{t}</p>)}</div>
      {children}
    </div>
  );
}

/** Left half: how it goes today. Right half: what this does about it. */
const HALVES = [
  [["Every team has its own market share", "Sales, brand and finance bring three numbers to one meeting."], ["One definition, approved once", "Everyone’s answer comes from the same one."]],
  [["Small questions wait for an analyst", "A simple “by region?” turns into a request in a queue."], ["Ask it in plain English", "Get the answer in a sentence, with a chart and the table."]],
  [["You can’t tell where a number came from", "So someone rebuilds it in Excel to be sure."], ["Every answer shows its working", "The definition, the dates and the SQL, one click away."]],
  [["AI sounds just as sure when it’s wrong", "A confident guess looks like a fact."], ["Guesses are labelled", "You see when AI wrote the SQL instead of your approved metrics."]],
];

// All three calculated from the diabetes sample data, Q2 2026.
const SHARES = [
  [18.2, "of all prescriptions in the market"],
  [37.2, "of prescriptions in its own drug class"],
  [49.8, "of prescriptions for patients new to a brand"],
] as const;

const QUESTIONS = 31;
const SCORES = [
  { label: "AI writing SQL on its own", right: 16, fill: "bg-chart-2" },
  { label: "This system", right: 24, fill: "bg-chart-1" },
];

const STACK = [
  ["Claude Haiku", "Reads questions and writes answers"],
  ["Claude Sonnet", "Drafts definitions, and writes SQL when none fits"],
  ["DuckDB", "Runs every query, locked to reading"],
  ["sqlglot", "Builds the SQL, and checks every query is read-only"],
  ["Python and FastAPI", "Serves the page and the API"],
  ["LangChain and LangGraph", "Moves each question from step to step"],
  ["MLflow", "Records every test run"],
  ["React and Tailwind CSS", "The pages you see"],
];

export function Landing() {
  return (
    <div className="overflow-x-clip">
      <header className={cn(WRAP, "flex min-h-[68px] items-center gap-4 sm:gap-6")}>
        <a href="/" className="type-ui flex items-center gap-2 font-semibold whitespace-nowrap"><Mark />Pharma Semantic SQL</a>
        <nav aria-label="Sections" className="type-ui ml-auto flex gap-6 text-muted-foreground max-sm:hidden">
          <a href="#why" className="py-2 hover:text-foreground">What it does</a>
          <a href="#how" className="py-2 hover:text-foreground">How it works</a>
          <a href="#stack" className="py-2 hover:text-foreground">Tech stack</a>
        </nav>
        <div className="max-sm:ml-auto"><ThemeToggle /></div>
      </header>

      <main>
        <section id="upload" className={cn(WRAP, "relative pt-8 pb-16")}>
          <DitherCapsule className="absolute -top-10 -right-[120px] w-[220px] opacity-50 md:-right-[170px] md:w-[420px] xl:-top-5 xl:-right-[90px] xl:w-[640px] xl:opacity-100" />
          <div className="relative grid max-w-[660px] gap-6">
            <h1 className="type-display max-w-[10.5em] text-balance max-sm:max-w-[7.2em] max-sm:text-[44px]">Upload your data here to get started</h1>
            <p className="type-lead max-w-[33em] text-muted-foreground">Then ask it questions in plain English. Every number comes from a definition you approved, and you can always see the SQL.</p>
            <Upload />
          </div>
        </section>

        <section id="why" className="border-y bg-sidebar">
          <div className={cn(WRAP, "py-16 md:py-24")}>
            <h2 className={cn(TITLE, "mx-auto text-center")}>Stop arguing about whose number is right</h2>
            <div aria-hidden="true" className="type-subheading mt-12 grid grid-cols-2 gap-1.5 text-muted-foreground max-md:hidden"><p className="pl-10">Today</p><p className="pl-10">With this</p></div>
            <ul className="mt-4 grid gap-4 max-md:mt-10">
              {HALVES.map(([[problem, why], [answer, how]]) => (
                <li key={problem} className="grid gap-1.5 md:grid-cols-2">
                  <div className="grid content-center gap-1 border bg-background px-6 py-6 max-md:rounded-t-[28px] md:rounded-l-[64px] md:px-10 md:py-7"><h3 className="type-subheading"><span className="type-small block text-muted-foreground md:sr-only">Today</span>{problem}</h3><p className="type-body text-muted-foreground">{why}</p></div>
                  <div className="grid content-center gap-1 bg-coral px-6 py-6 text-coral-foreground max-md:rounded-b-[28px] md:rounded-r-[64px] md:px-10 md:py-7"><h3 className="type-subheading"><span className="type-small block md:sr-only">With this</span>{answer}</h3><p className="type-body">{how}</p></div>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section>
          <Split title="One question, three market shares" text={[
            "All three numbers are correct for Glucavex in Q2 2026. They just define “market share” differently, which is how sales, brand and market access end up arguing.",
            "Here you pick the definition once. Every answer uses it, and every answer shows it."]}>
            <dl className="divide-y">
              {SHARES.map(([share, of]) => (
                <div key={share} className="grid grid-cols-[116px_1fr] items-center gap-4 py-6 sm:grid-cols-[150px_1fr]">
                  <dt className="type-figure max-sm:text-[34px]">{share}%</dt>
                  <dd className="type-ui"><span aria-hidden="true" className="mb-2 block h-3.5 rounded-r-sm bg-muted"><span className="block h-full rounded-r-[4px] bg-chart-1" style={{ width: `${share}%` }} /></span>{of}</dd>
                </div>
              ))}
            </dl>
          </Split>
        </section>

        <section>
          <Split title={`Definitions took it from 16 right to 24, out of ${QUESTIONS}`} text={[
            "The same 31 questions went to an AI writing SQL on its own and to this system. An answer counts only when the whole result matches one checked by hand.",
            "Four of the seven misses are questions no definition covers. Those answers always carry a warning."]}>
            <div className="grid gap-8">
              {SCORES.map(({ label, right, fill }) => (
                <div key={label} role="img" aria-label={`${label}: ${right} of ${QUESTIONS} right`}>
                  <p className="type-ui flex items-baseline gap-3"><b className="type-figure">{right}</b>{label}</p>
                  <div className="mt-3 grid grid-cols-[repeat(16,1fr)] gap-x-1.5 gap-y-2">
                    {Array.from({ length: QUESTIONS }, (_, i) => <i key={i} className={cn("h-3 rounded-pill", i < right ? fill : "border bg-muted")} />)}
                  </div>
                </div>
              ))}
              <p className="type-small text-muted-foreground">Diabetes sample data, December 2026.</p>
            </div>
          </Split>
        </section>

        <section id="how" className="border-y bg-sidebar">
          <div className={cn(WRAP, "py-16 md:py-24")}>
            <h2 className={TITLE}>AI reads the question. Code calculates the number.</h2>
            <p className="type-lead mt-4 text-muted-foreground">Follow one real question through: “What is Glucavex market share by region in Q2 2026?”</p>
            <HowItWorks />
          </div>
        </section>

        <section id="stack">
          <div className={cn(WRAP, "py-16 md:py-24")}>
            <h2 className={TITLE}>What happens to every question</h2>
            <p className="type-lead mt-4 max-w-[42em] text-muted-foreground">Your approved metrics come first. AI writes SQL only when none of them covers the question, and that SQL goes through the same checks.</p>
            <Architecture />
            <h3 className="type-heading mt-16">What it’s built with</h3>
            <dl className="mt-4 grid gap-x-16 border-t md:grid-cols-2">
              {STACK.map(([what, does]) => (
                <div key={what} className="grid items-baseline gap-x-4 border-b py-3 sm:grid-cols-2"><dt className="type-subheading">{what}</dt><dd className="type-ui text-muted-foreground">{does}</dd></div>
              ))}
            </dl>
          </div>
        </section>
      </main>

      <footer className={cn(WRAP, "flex flex-wrap items-center justify-between gap-x-8 gap-y-2 py-8")}>
        <p className="type-subheading">Made by Nimish Shukla</p>
        <p className="type-small text-muted-foreground">All brands, prescribers and numbers in the sample data are fictional.</p>
      </footer>
    </div>
  );
}
