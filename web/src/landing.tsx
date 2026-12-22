import type { ReactNode } from "react";
import { ArrowRight, Upload as UploadIcon } from "lucide-react";
import { DitherCapsule } from "@/components/dither-capsule";
import { Demo } from "@/components/landing/demo";
import { Halves } from "@/components/landing/halves";
import { HowItWorks } from "@/components/landing/how-it-works";
import { Privacy } from "@/components/landing/privacy";
import { QUESTIONS, Scores } from "@/components/landing/scores";
import { ThreeShares } from "@/components/landing/three-shares";
import { Mark } from "@/components/mark";
import { ThemeToggle } from "@/components/theme-toggle";
import { Button } from "@/components/ui/button";
import { Upload } from "@/components/upload";
import { chatUrl } from "@/lib/api";
import { cn } from "@/lib/utils";

const WRAP = "mx-auto w-full max-w-[1240px] px-4 sm:px-8";
const TITLE = "type-title max-w-[17em] text-balance max-sm:text-[30px]";
const LEAD = "type-lead mt-4 max-w-[42em] text-muted-foreground";

const Section = ({ id, tint, children }: { id?: string; tint?: boolean; children: ReactNode }) => (
  <section id={id} className={cn(tint && "border-y bg-sidebar")}><div className={cn(WRAP, "py-16 md:py-28")}>{children}</div></section>
);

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
          <a href="#demo" className="py-2 hover:text-foreground">See it work</a>
          <a href="#why" className="py-2 hover:text-foreground">Why</a>
          <a href="#how" className="py-2 hover:text-foreground">How it works</a>
          <a href="#stack" className="py-2 hover:text-foreground">Tech stack</a>
          <a href="#privacy" className="py-2 hover:text-foreground">Privacy</a>
        </nav>
        <div className="max-sm:ml-auto"><ThemeToggle /></div>
      </header>

      <main>
        <section id="upload" className={cn(WRAP, "relative pt-8 pb-16")}>
          <DitherCapsule className="absolute -top-[118px] -right-[122px] w-[200px] opacity-60 md:-right-[170px] md:w-[420px] xl:-top-5 xl:-right-[90px] xl:w-[640px] xl:opacity-100" />
          <div className="relative grid max-w-[660px] gap-6">
            <h1 className="type-display max-w-[10.5em] text-balance max-sm:text-[clamp(30px,9.6vw,44px)]">Upload your data here to get started</h1>
            <p className="type-lead max-w-[33em] text-muted-foreground">Then ask it questions in plain English. Every number comes from a definition you approved, and you can always see the SQL.</p>
            <Upload />
          </div>
        </section>

        <Section id="demo" tint>
          <h2 className={TITLE}>Ask a question, get a number you can check</h2>
          <p className={LEAD}>Three questions on the diabetes sample data. Switch the chart, or open the SQL behind it.</p>
          <Demo />
        </Section>

        <Section id="why">
          <h2 className={cn(TITLE, "mx-auto text-center")}>Stop arguing about whose number is right</h2>
          <Halves />
        </Section>

        <ThreeShares />

        <Section>
          <div className="grid items-center gap-12 md:grid-cols-2 md:gap-16">
            <div className="grid gap-4">
              <h2 className={TITLE}>Definitions took it from 16 right to 24, out of {QUESTIONS}</h2>
              <p className="type-body max-w-[34em]">The same {QUESTIONS} questions went to an AI writing SQL on its own and to this system. An answer counts only when the whole result matches one checked by hand.</p>
              <p className="type-body max-w-[34em]">Four of the seven misses are questions no definition covers. Those answers always carry a warning.</p>
            </div>
            <Scores />
          </div>
        </Section>

        <Section id="how" tint>
          <h2 className={TITLE}>AI reads, code calculates</h2>
          <p className={LEAD}>Your approved metrics come first. AI writes SQL only when none of them covers the question, and that SQL goes through the same checks.</p>
          <HowItWorks />
        </Section>

        <Section id="stack">
          <h2 className={TITLE}>What it’s built with</h2>
          <p className={LEAD}>One command runs the page, the API and the database on your own computer.</p>
          <dl className="mt-10 grid gap-x-16 border-t md:grid-cols-2">
            {STACK.map(([what, does]) => (
              <div key={what} className="grid items-baseline gap-x-4 border-b py-4 sm:grid-cols-2"><dt className="type-subheading">{what}</dt><dd className="type-ui text-muted-foreground">{does}</dd></div>
            ))}
          </dl>
        </Section>

        <Section id="privacy" tint>
          <h2 className={TITLE}>Know what leaves your computer</h2>
          <p className={LEAD}>Results can contain rows from your data, so don’t upload anything that identifies a patient.</p>
          <Privacy />
        </Section>

        <section className="relative overflow-hidden bg-stage text-stage-foreground">
          <DitherCapsule className="absolute -right-24 -bottom-28 w-[300px] opacity-60 md:-top-24 md:right-0 md:bottom-auto md:w-[620px] md:opacity-100" />
          <div className={cn(WRAP, "relative grid min-h-[440px] content-center justify-items-start gap-6 py-20 max-md:pb-56")}>
            <h2 className="type-display max-w-[9em] text-balance max-sm:text-[40px]">Try it on your own numbers</h2>
            <div className="flex flex-wrap gap-3">
              <Button asChild variant="primary" size="lg" className="bg-coral text-coral-foreground hover:not-disabled:bg-coral/90"><a href="#upload"><UploadIcon aria-hidden="true" />Upload your data</a></Button>
              <Button asChild size="lg" className="border-stage-muted bg-transparent hover:not-disabled:bg-stage-line hover:not-disabled:text-stage-foreground"><a href={chatUrl("diabetes")}>Open the sample chat<ArrowRight aria-hidden="true" /></a></Button>
            </div>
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
